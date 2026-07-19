"""Job schedulati (sez. 9 del documento requisiti):

- ogni ora: controlla nuovi sondaggi (esegue tutti i crawler attivi)
- ogni notte: ricalcola aggregati
- ogni settimana: ricalcola affidabilità istituti

Ogni job registra la propria esecuzione in `crawler_runs` (log
consultabile dall'area admin, sez. 13) e non lascia mai la sessione DB
in uno stato sporco: in caso di eccezione fa rollback e marca la run
come 'errore', poi rilancia l'eccezione perché lo scheduler la registri.
"""

from __future__ import annotations

import logging
import re
import unicodedata
from datetime import date, datetime, timedelta

from sqlalchemy.orm import Session

from pollhub.crawler import REGISTRO_CRAWLER
from pollhub.crawler.registro_nazionale_sondaggi import (
    ATTRIBUZIONE as _ATTRIBUZIONE_REGISTRO_NAZIONALE,
    URL_REPO as _URL_REGISTRO_NAZIONALE,
    estrai_sondaggi as _estrai_sondaggi_registro_nazionale,
    fetch_csv as _fetch_csv_registro_nazionale,
)
from pollhub.db.session import SessionLocal
from pollhub.models.aggregate import Aggregate
from pollhub.models.crawler_run import CrawlerRun
from pollhub.models.election import Election, ElectionResult
from pollhub.models.party import Coalition, Party
from pollhub.models.poll import Poll, PollResult
from pollhub.models.pollster import Pollster
from pollhub.services.aggregation import PuntoSondaggio, calcola_aggregato_giornaliero
from pollhub.services.normalization import (
    UnknownPartyAliasError,
    carica_mappa_alias,
    normalizza_partito,
)
from pollhub.services.reliability import ConfrontoPartito, calcola_affidabilita_e_bias

logger = logging.getLogger("pollhub.scheduler")

# Finestra di storico caricata per calcolare gli aggregati. Deve coprire
# almeno trend90 con margine: 400 giorni bastano anche se un partito ha
# poche rilevazioni recenti. TODO: sostituire con una tabella di
# statistiche pre-aggregate se le query diventano un collo di bottiglia.
FINESTRA_STORICO_GIORNI = 400

# Un sondaggio è considerato "l'ultima previsione prima del voto" solo se
# rilevato entro questa finestra dall'elezione: sondaggi più vecchi non
# sono un test equo dell'accuratezza dell'istituto.
FINESTRA_GIORNI_PRE_ELEZIONE = 21


def _apri_run(db: Session, tipo_job: str, pollster_id: int | None = None) -> CrawlerRun:
    run = CrawlerRun(
        pollster_id=pollster_id,
        tipo_job=tipo_job,
        iniziato_il=datetime.utcnow(),
        stato="in_corso",
    )
    db.add(run)
    db.commit()
    db.refresh(run)
    return run


def _chiudi_run(db: Session, run: CrawlerRun, *, stato: str, messaggio: str, n: int | None = None) -> None:
    run.terminato_il = datetime.utcnow()
    run.stato = stato
    run.messaggio = messaggio
    run.nuovi_sondaggi = n
    db.add(run)
    db.commit()


def _sondaggio_gia_presente(db: Session, pollster_id: int, data_rilevazione, committente: str | None) -> bool:
    query = db.query(Poll).filter(
        Poll.pollster_id == pollster_id,
        Poll.data_rilevazione == data_rilevazione,
    )
    # committente NULL richiede IS NULL, non "= NULL"
    query = query.filter(Poll.committente.is_(None)) if committente is None else query.filter(
        Poll.committente == committente
    )
    return db.query(query.exists()).scalar()


def _importa_sondaggi_pollster(
    db: Session, pollster: Pollster, mappa_alias: dict[str, str]
) -> tuple[int, set[str]]:
    """Esegue il crawler di un istituto e persiste i sondaggi nuovi.

    Restituisce (numero di sondaggi nuovi importati, alias non
    riconosciuti incontrati). Un alias sconosciuto NON blocca l'intero
    sondaggio: i partiti riconosciuti vengono comunque salvati, quelli
    sconosciuti vengono segnalati nel log della run perché l'admin li
    mappi in party_aliases (mai indovinati automaticamente).
    """
    crawler_cls = REGISTRO_CRAWLER.get(pollster.slug)
    if crawler_cls is None:
        logger.warning("Nessun crawler registrato per il pollster slug=%s", pollster.slug)
        return 0, set()

    record_grezzi = crawler_cls().run()

    alias_sconosciuti: set[str] = set()
    n_nuovi = 0

    for record in record_grezzi:
        if _sondaggio_gia_presente(db, pollster.id, record.data_rilevazione, record.committente):
            continue

        poll = Poll(
            pollster_id=pollster.id,
            data_rilevazione=record.data_rilevazione,
            data_pubblicazione=record.data_pubblicazione,
            committente=record.committente,
            campione=record.campione,
            metodo=record.metodo,
            fonte=record.fonte,
            url=record.url,
            note=record.note,
            raw_payload=record.raw_payload,
            stato="attivo",
            inserito_da="crawler",
        )

        almeno_un_risultato = False
        for risultato_grezzo in record.risultati:
            try:
                sigla = normalizza_partito(risultato_grezzo.nome_partito_raw, mappa_alias)
            except UnknownPartyAliasError:
                alias_sconosciuti.add(risultato_grezzo.nome_partito_raw)
                continue

            partito = db.query(Party).filter(Party.sigla == sigla).first()
            if partito is None:
                alias_sconosciuti.add(f"{risultato_grezzo.nome_partito_raw} (-> {sigla}, partito assente)")
                continue

            poll.risultati.append(
                PollResult(party_id=partito.id, percentuale=risultato_grezzo.percentuale)
            )
            almeno_un_risultato = True

        if not almeno_un_risultato:
            # Un sondaggio senza nessun risultato normalizzabile non ha
            # senso da persistere: verrebbe mostrato vuoto in dashboard.
            continue

        db.add(poll)
        n_nuovi += 1

    db.commit()
    return n_nuovi, alias_sconosciuti


# Slug già presenti in pollsters (vedi schema.sql) che il registro
# nazionale può ripresentare con una ragione sociale diversa (es. "SWG
# S.p.A." invece di "SWG"): se non intercettati, ogni riga creerebbe un
# secondo Pollster duplicato, frammentando affidabilità e dashboard
# invece di arricchire lo storico già raccolto dal crawler Wikipedia
# per quello stesso istituto. Il match è per sottostringa sul nome
# normalizzato (minuscolo, senza spazi/punteggiatura), quindi "Ipsos
# Doxa" -> contiene "ipsos" -> stesso pollster slug="ipsos".
_SLUG_ISTITUTI_NOTI = [
    "swg", "tecne", "ipsos", "emg", "euromedia", "quorum", "demopolis", "noto", "youtrend",
]


def _senza_accenti(testo: str) -> str:
    """'Tecnè' -> 'tecne'. Senza questo passaggio, [^a-z0-9]+ tratterebbe
    le lettere accentate (è, à, ò...) come separatori da eliminare
    invece che trascriverle, troncando nomi come 'Tecnè Srl' in 'tecn'
    invece di 'tecne'."""
    scomposto = unicodedata.normalize("NFKD", testo)
    return "".join(c for c in scomposto if not unicodedata.combining(c))


def _normalizza_nome_istituto(nome: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", _senza_accenti(nome.lower()))


def _slug_da_nome_istituto(nome: str) -> str:
    slug = re.sub(r"\b(s\.?p\.?a\.?|s\.?r\.?l\.?)\b", "", _senza_accenti(nome.lower()))
    slug = re.sub(r"[^a-z0-9]+", "_", slug).strip("_")
    return slug or "istituto_sconosciuto"


def _ottieni_o_crea_pollster(db: Session, nome_grezzo: str) -> Pollster:
    """Trova il Pollster corrispondente a un nome così come compare nel
    registro nazionale, riusando uno slug già noto quando possibile
    (vedi _SLUG_ISTITUTI_NOTI) o creandone uno nuovo altrimenti. Un
    istituto mai visto prima (es. un nuovo sondaggista che inizia a
    pubblicare) entra così automaticamente nel dataset, senza dover
    aggiornare schema.sql a mano ogni volta."""
    normalizzato = _normalizza_nome_istituto(nome_grezzo)
    for slug_noto in _SLUG_ISTITUTI_NOTI:
        if slug_noto in normalizzato:
            pollster = db.query(Pollster).filter(Pollster.slug == slug_noto).first()
            if pollster is not None:
                return pollster
            break  # slug noto ma non ancora in DB: cade nel ramo "crea nuovo" sotto

    slug = _slug_da_nome_istituto(nome_grezzo)
    pollster = db.query(Pollster).filter(Pollster.slug == slug).first()
    if pollster is not None:
        return pollster

    pollster = Pollster(nome=nome_grezzo, slug=slug, attivo=True)
    db.add(pollster)
    db.commit()
    db.refresh(pollster)
    logger.info("Nuovo istituto censito dal registro nazionale: %s (slug=%s)", nome_grezzo, slug)
    return pollster


def importa_registro_nazionale(db: Session, piu_recente_di: date | None = None) -> tuple[int, int, set[str]]:
    """Importa i sondaggi dal registro nazionale (vedi
    pollhub/crawler/registro_nazionale_sondaggi.py per il perché di
    questa fonte). A differenza degli altri crawler, una singola
    esecuzione copre TUTTI gli istituti in un colpo solo: il CSV
    sorgente non è diviso per pollster.

    `piu_recente_di`: se indicato, ignora le righe con data precedente
    (usato dal job schedulato normale per non rielaborare ogni volta
    oltre un decennio di storico; lo script di backfill lo lascia a
    None per importare tutto).

    Restituisce (sondaggi importati, righe scartate per formato,
    alias di partito non riconosciuti)."""
    testo_csv = _fetch_csv_registro_nazionale()
    righe = _estrai_sondaggi_registro_nazionale(testo_csv)

    mappa_alias = carica_mappa_alias(db)
    gia_aggiunti_in_questo_run: set[tuple[int, date, str | None]] = set()
    n_importati = 0
    n_scartati = 0
    alias_sconosciuti_totali: set[str] = set()

    for riga in righe:
        if piu_recente_di is not None and riga.data < piu_recente_di:
            continue

        pollster = _ottieni_o_crea_pollster(db, riga.realizzatore)

        chiave_dedup = (pollster.id, riga.data, riga.committente)
        if chiave_dedup in gia_aggiunti_in_questo_run:
            continue
        if _sondaggio_gia_presente(db, pollster.id, riga.data, riga.committente):
            continue
        gia_aggiunti_in_questo_run.add(chiave_dedup)

        poll = Poll(
            pollster_id=pollster.id,
            data_rilevazione=riga.data,
            data_pubblicazione=riga.data,
            committente=riga.committente,
            campione=None,
            metodo=None,
            fonte=_ATTRIBUZIONE_REGISTRO_NAZIONALE,
            url=_URL_REGISTRO_NAZIONALE,
            note=riga.titolo,
            indecisi=riga.indecisi,
            affluenza=riga.affluenza,
            raw_payload={"titolo": riga.titolo, "domanda": riga.domanda},
            stato="attivo",
            inserito_da="registro_nazionale",
        )

        almeno_un_risultato = False
        for risultato_grezzo in riga.risultati:
            try:
                sigla = normalizza_partito(risultato_grezzo.nome_partito_raw, mappa_alias)
            except UnknownPartyAliasError:
                alias_sconosciuti_totali.add(risultato_grezzo.nome_partito_raw)
                continue

            partito = db.query(Party).filter(Party.sigla == sigla).first()
            if partito is None:
                continue

            poll.risultati.append(
                PollResult(party_id=partito.id, percentuale=risultato_grezzo.percentuale)
            )
            almeno_un_risultato = True

        if not almeno_un_risultato:
            n_scartati += 1
            continue

        db.add(poll)
        n_importati += 1

        if n_importati % 20 == 0:
            db.commit()  # commit periodico: un backfill di anni di dati non deve perdere tutto se interrotto

    db.commit()
    return n_importati, n_scartati, alias_sconosciuti_totali


def backfill_indecisi_affluenza(db: Session) -> int:
    """Aggiorna indecisi/affluenza sui sondaggi del registro nazionale
    già importati PRIMA che questi due campi esistessero (vedi
    models/poll.py e crawler/registro_nazionale_sondaggi.py).

    A differenza di `importa_registro_nazionale`, qui lo scopo non è
    inserire sondaggi nuovi (quelli li prende già il job normale) ma
    fare UPDATE dei pochi già presenti con indecisi/affluenza ancora
    NULL — un one-off, non va richiamato dal job schedulato.
    Restituisce il numero di sondaggi aggiornati."""
    testo_csv = _fetch_csv_registro_nazionale()
    righe = _estrai_sondaggi_registro_nazionale(testo_csv)

    n_aggiornati = 0
    for riga in righe:
        if riga.indecisi is None and riga.affluenza is None:
            continue

        pollster = _ottieni_o_crea_pollster(db, riga.realizzatore)
        poll = (
            db.query(Poll)
            .filter(Poll.pollster_id == pollster.id, Poll.data_rilevazione == riga.data)
            .filter(Poll.committente.is_(None) if riga.committente is None else Poll.committente == riga.committente)
            .first()
        )
        if poll is None or (poll.indecisi is not None or poll.affluenza is not None):
            continue  # sondaggio non ancora importato, o gia' aggiornato in un run precedente

        poll.indecisi = riga.indecisi
        poll.affluenza = riga.affluenza
        n_aggiornati += 1

    db.commit()
    return n_aggiornati


# Finestra usata da job_controlla_nuovi_sondaggi per il registro
# nazionale: quel job gira spesso (ogni ora), quindi non serve
# rileggere anni di CSV ad ogni esecuzione — un margine di 60 giorni è
# ampiamente sufficiente a coprire anche uno scheduler fermo per un
# po', mentre il backfill completo resta compito dello script separato
# scripts/seed_registro_nazionale.py.
FINESTRA_GIORNI_REGISTRO_NAZIONALE = 60


def job_controlla_nuovi_sondaggi() -> int:
    """Esegue tutti i crawler attivi e importa i nuovi sondaggi trovati.

    Per ogni pollster attivo con un crawler registrato: esegue il
    crawler, normalizza i nomi partito tramite party_aliases, deduplica
    su (pollster_id, data_rilevazione, committente) e persiste i
    sondaggi nuovi. Registra una run per-istituto in crawler_runs.

    In coda, importa anche il registro nazionale dei sondaggi (vedi
    pollhub/crawler/registro_nazionale_sondaggi.py): a differenza degli
    altri crawler copre tutti gli istituti con un'unica esecuzione, non
    associata a un pollster specifico (CrawlerRun.pollster_id=None).

    Restituisce il totale di sondaggi nuovi importati su tutti gli istituti.
    """
    db = SessionLocal()
    totale_nuovi = 0
    try:
        mappa_alias = carica_mappa_alias(db)
        pollsters = db.query(Pollster).filter(Pollster.attivo.is_(True)).all()

        for pollster in pollsters:
            run = _apri_run(db, "crawler", pollster_id=pollster.id)
            try:
                n_nuovi, alias_sconosciuti = _importa_sondaggi_pollster(db, pollster, mappa_alias)
                totale_nuovi += n_nuovi
                messaggio = "OK"
                if alias_sconosciuti:
                    messaggio = (
                        "Importato con alias non riconosciuti (da mappare in party_aliases): "
                        + ", ".join(sorted(alias_sconosciuti))
                    )
                _chiudi_run(db, run, stato="ok", messaggio=messaggio, n=n_nuovi)
                logger.info(
                    "Crawler %s: %d nuovi sondaggi (%s)", pollster.slug, n_nuovi, messaggio
                )
            except Exception as exc:  # noqa: BLE001 - isolare il fallimento di un istituto dagli altri
                db.rollback()
                _chiudi_run(db, run, stato="errore", messaggio=str(exc))
                logger.exception("Crawler %s fallito", pollster.slug)

        run_registro = _apri_run(db, "registro_nazionale", pollster_id=None)
        try:
            soglia = date.today() - timedelta(days=FINESTRA_GIORNI_REGISTRO_NAZIONALE)
            n_nuovi, n_scartati, alias_sconosciuti = importa_registro_nazionale(db, piu_recente_di=soglia)
            totale_nuovi += n_nuovi
            messaggio = f"{n_nuovi} importati, {n_scartati} scartati per formato"
            if alias_sconosciuti:
                messaggio += ". Alias non riconosciuti: " + ", ".join(sorted(alias_sconosciuti))
            _chiudi_run(db, run_registro, stato="ok", messaggio=messaggio, n=n_nuovi)
            logger.info("Registro nazionale: %s", messaggio)
        except Exception as exc:  # noqa: BLE001 - non deve bloccare gli altri crawler già eseguiti sopra
            db.rollback()
            _chiudi_run(db, run_registro, stato="errore", messaggio=str(exc))
            logger.exception("Import registro nazionale fallito")

        return totale_nuovi
    finally:
        db.close()


def job_ricalcola_aggregati(oggi: date | None = None) -> int:
    """Ricalcola la tabella `aggregate` per tutti i partiti attivi.

    Per ogni partito attivo carica i sondaggi validi (stato='attivo')
    degli ultimi FINESTRA_STORICO_GIORNI giorni, calcola media/media
    pesata/trend con `services.aggregation` e fa upsert della riga del
    giorno in `aggregate`. Restituisce il numero di partiti processati.
    """
    oggi = oggi or date.today()
    db = SessionLocal()
    run = _apri_run(db, "aggregation")
    n_processati = 0
    try:
        soglia_storico = oggi - timedelta(days=FINESTRA_STORICO_GIORNI)

        partiti = db.query(Party).filter(Party.attivo.is_(True)).all()
        for partito in partiti:
            righe = (
                db.query(
                    PollResult.percentuale,
                    Poll.data_rilevazione,
                    Poll.campione,
                    Pollster.affidabilita,
                )
                .join(Poll, PollResult.poll_id == Poll.id)
                .join(Pollster, Poll.pollster_id == Pollster.id)
                .filter(PollResult.party_id == partito.id)
                .filter(Poll.stato == "attivo")
                .filter(Poll.data_rilevazione >= soglia_storico)
                .filter(Poll.data_rilevazione <= oggi)
                .all()
            )

            punti = [
                PuntoSondaggio(
                    data_rilevazione=data_rilevazione,
                    percentuale=float(percentuale),
                    campione=campione,
                    # affidabilita è in scala 0-100; un istituto non ancora
                    # valutato (NULL) parte da piena fiducia (1.0), corretta
                    # al ribasso solo dopo il primo ricalcolo settimanale.
                    affidabilita_istituto=(
                        float(affidabilita) / 100 if affidabilita is not None else 1.0
                    ),
                )
                for percentuale, data_rilevazione, campione, affidabilita in righe
            ]

            valori = calcola_aggregato_giornaliero(punti, oggi)

            aggregato_precedente = (
                db.query(Aggregate)
                .filter(Aggregate.party_id == partito.id, Aggregate.data == oggi - timedelta(days=1))
                .first()
            )
            variazione = None
            if (
                aggregato_precedente is not None
                and aggregato_precedente.media_pesata is not None
                and valori["media_pesata"] is not None
            ):
                variazione = round(
                    valori["media_pesata"] - float(aggregato_precedente.media_pesata), 2
                )

            riga_esistente = (
                db.query(Aggregate)
                .filter(Aggregate.party_id == partito.id, Aggregate.data == oggi)
                .first()
            )
            if riga_esistente is None:
                riga_esistente = Aggregate(party_id=partito.id, data=oggi)

            riga_esistente.media = valori["media"]
            riga_esistente.media_pesata = valori["media_pesata"]
            riga_esistente.trend7 = valori["trend7"]
            riga_esistente.trend30 = valori["trend30"]
            riga_esistente.trend90 = valori["trend90"]
            riga_esistente.variazione = variazione
            riga_esistente.n_sondaggi = valori["n_sondaggi"]

            db.add(riga_esistente)
            n_processati += 1

        db.commit()
        _chiudi_run(db, run, stato="ok", messaggio="Ricalcolo completato", n=n_processati)
        logger.info("Job notturno: ricalcolati %d aggregati per il %s", n_processati, oggi)
        return n_processati
    except Exception as exc:  # noqa: BLE001 - vogliamo loggare qualunque errore e rilanciare
        db.rollback()
        _chiudi_run(db, run, stato="errore", messaggio=str(exc))
        logger.exception("Job notturno: ricalcolo aggregati fallito")
        raise
    finally:
        db.close()


def _confronti_per_elezione(db: Session, elezione: Election) -> dict[int, list[ConfrontoPartito]]:
    """Per una singola elezione: prende l'ultimo sondaggio di ogni
    istituto entro FINESTRA_GIORNI_PRE_ELEZIONE giorni prima del voto e
    lo confronta col risultato reale, partito per partito. Restituisce
    i confronti raggruppati per pollster_id."""
    risultati_elezione = {
        er.party_id: float(er.percentuale)
        for er in db.query(ElectionResult).filter(ElectionResult.election_id == elezione.id)
    }
    if not risultati_elezione:
        return {}

    soglia_inizio = elezione.data - timedelta(days=FINESTRA_GIORNI_PRE_ELEZIONE)
    candidati = (
        db.query(Poll)
        .filter(Poll.stato == "attivo")
        .filter(Poll.data_rilevazione >= soglia_inizio)
        .filter(Poll.data_rilevazione <= elezione.data)
        .order_by(Poll.data_rilevazione.desc())
        .all()
    )

    # Solo l'ULTIMO sondaggio di ciascun istituto prima del voto: grazie
    # all'ORDER BY discendente, il primo che incontriamo per ogni
    # pollster_id è già quello più recente.
    ultimo_per_pollster: dict[int, Poll] = {}
    for poll in candidati:
        ultimo_per_pollster.setdefault(poll.pollster_id, poll)

    confronti: dict[int, list[ConfrontoPartito]] = {}
    for pollster_id, poll in ultimo_per_pollster.items():
        for pr in poll.risultati:
            if pr.party_id not in risultati_elezione:
                continue
            partito = db.get(Party, pr.party_id)
            coalizione_sigla = None
            if partito is not None and partito.coalizione_id is not None:
                coalizione = db.get(Coalition, partito.coalizione_id)
                coalizione_sigla = coalizione.sigla if coalizione else None
            confronti.setdefault(pollster_id, []).append(
                ConfrontoPartito(
                    party_id=pr.party_id,
                    coalizione_sigla=coalizione_sigla,
                    percentuale_sondaggio=float(pr.percentuale),
                    percentuale_reale=risultati_elezione[pr.party_id],
                )
            )
    return confronti


def job_ricalcola_affidabilita() -> int:
    """Ricalcola affidabilita/bias per ogni istituto.

    Per ogni elezione presente in `elections`, confronta l'ultimo
    sondaggio di ciascun istituto prima del voto con `election_results`,
    poi aggrega tutti i confronti (su tutte le elezioni) per istituto e
    ne deriva affidabilita/bias con `services.reliability`. Un istituto
    senza alcun sondaggio a ridosso di un'elezione reale non viene
    toccato (resta con l'affidabilita precedente, se presente).
    """
    db = SessionLocal()
    run = _apri_run(db, "reliability")
    n_aggiornati = 0
    try:
        elezioni = db.query(Election).order_by(Election.data).all()

        confronti_per_pollster: dict[int, list[ConfrontoPartito]] = {}
        for elezione in elezioni:
            for pollster_id, confronti in _confronti_per_elezione(db, elezione).items():
                confronti_per_pollster.setdefault(pollster_id, []).extend(confronti)

        for pollster_id, confronti in confronti_per_pollster.items():
            affidabilita, bias = calcola_affidabilita_e_bias(confronti)
            pollster = db.get(Pollster, pollster_id)
            if pollster is None or affidabilita is None:
                continue
            pollster.affidabilita = affidabilita
            pollster.bias = bias
            db.add(pollster)
            n_aggiornati += 1

        db.commit()
        messaggio = f"{n_aggiornati} istituti aggiornati su {len(elezioni)} elezioni analizzate"
        _chiudi_run(db, run, stato="ok", messaggio=messaggio, n=n_aggiornati)
        logger.info("Job settimanale: %s", messaggio)
        return n_aggiornati
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        _chiudi_run(db, run, stato="errore", messaggio=str(exc))
        logger.exception("Job settimanale: ricalcolo affidabilità fallito")
        raise
    finally:
        db.close()
