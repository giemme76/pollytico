"""Simulatore elettorale.

La legge elettorale italiana cambia nel tempo: per questo la logica di
conversione voti -> seggi è isolata dietro l'interfaccia `ElectoralLaw`,
mai hard-coded dentro il simulatore. All'11 luglio 2026 la legge in
vigore era il Rosatellum bis (L. 165/2017); l'8 ottobre 2026 la Camera ha
approvato in via definitiva la riforma (proporzionale con premio di
maggioranza, "Stabilicum"/"Melonellum"), implementata in `StabilicumLaw`
e usata di default dalla pagina Simulatore. Il Rosatellum resta
disponibile per confronti/storico.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field


@dataclass
class RisultatoSimulazione:
    seggi_camera: dict[str, int]
    seggi_senato: dict[str, int]
    coalizione_vincente: str | None
    maggioranza_assoluta: bool
    #: numeri intermedi utili per audit/debug (es. seggi non simulati,
    #: seggi per coalizione) - non è pensato per essere mostrato tal quale
    #: in UI.
    dettaglio: dict = field(default_factory=dict)


class ElectoralLaw(ABC):
    """Contratto per una legge elettorale simulabile."""

    nome: str

    @abstractmethod
    def alloca_seggi(
        self,
        percentuali_partiti: dict[str, float],
        coalizioni_partiti: dict[str, str] | None = None,
    ) -> RisultatoSimulazione:
        """percentuali_partiti: {sigla_partito: percentuale_voti}.

        coalizioni_partiti: {sigla_partito: sigla_coalizione}, opzionale.
        Un partito assente dal dizionario corre da solo (soglia di lista
        singola, non di coalizione). Necessario perché le soglie di
        sbarramento italiane dipendono dall'appartenenza a una coalizione.
        """
        raise NotImplementedError


def _hare_maggiori_resti(voti: dict[str, float], seggi_totali: int) -> dict[str, int]:
    """Riparto proporzionale con quoziente naturale (Hare) e maggiori resti:
    il metodo usato dal Rosatellum per la quota proporzionale. Conserva
    sempre esattamente `seggi_totali` (a differenza di arrotondamenti
    indipendenti), quindi è il metodo giusto ogni volta che serve
    ripartire un numero FISSO di seggi tra più liste."""
    totale = sum(voti.values())
    seggi = {chiave: 0 for chiave in voti}
    if totale <= 0 or seggi_totali <= 0:
        return seggi

    quota = totale / seggi_totali
    resti = {}
    assegnati = 0
    for chiave, v in voti.items():
        interi = int(v // quota)
        seggi[chiave] = interi
        resti[chiave] = v - interi * quota
        assegnati += interi

    rimanenti = seggi_totali - assegnati
    for chiave in sorted(resti, key=resti.get, reverse=True)[:rimanenti]:
        seggi[chiave] += 1
    return seggi


class RosatellumBisLaw(ElectoralLaw):
    """Legge elettorale in vigore (Rosatellum bis, L. 165/2017): 37% dei
    seggi in collegi uninominali a maggioritario, 61% in proporzionale
    con sbarramento, il resto (Valle d'Aosta + circoscrizione estero) non
    simulato per partito.

    Semplificazioni dichiarate rispetto alla legge reale (documentate qui
    perché chi userà questo simulatore deve saperle):

    1. La quota proporzionale è calcolata con quoziente naturale e
       maggiori resti A LIVELLO NAZIONALE. La legge reale riparte i seggi
       tra coalizioni/liste a livello nazionale ma poi li assegna ai
       singoli collegi plurinominali regione per regione: l'aggregato
       nazionale qui prodotto è corretto, la distribuzione territoriale
       (che qui non serve, dato che i sondaggi sono nazionali) non è
       simulata.
    2. I collegi uninominali (maggioritari) NON sono simulati collegio
       per collegio: servirebbero sondaggi a livello di singolo collegio,
       che non esistono. I loro seggi sono assegnati alle coalizioni con
       la "cube law", un modello di scienza politica che approssima
       l'amplificazione tipica dei sistemi a turno unico (seggi
       proporzionali al voto elevato a un esponente > 1, cfr. Kendall-
       Stuart 1950), NON tarato su dati elettorali italiani reali.
    3. Regole particolari di Trentino-Alto Adige e Valle d'Aosta non sono
       modellate.

    TODO: sostituire punto 2 con una simulazione collegio per collegio
    quando saranno disponibili sondaggi/stime a livello di collegio, e
    calibrare l'esponente della cube law sui risultati elettorali reali
    2018/2022.
    """

    nome = "rosatellum_bis"

    SOGLIA_LISTA_SINGOLA = 3.0
    SOGLIA_COALIZIONE = 10.0
    SOGLIA_LISTA_IN_COALIZIONE = 3.0
    ESPONENTE_MAGGIORITARIO = 3.0  # cube law

    SEGGI_CAMERA_UNINOMINALI = 147
    SEGGI_CAMERA_PROPORZIONALI = 245
    SEGGI_CAMERA_ALTRI = 8  # Valle d'Aosta + estero, non simulati per partito
    TOTALE_CAMERA = 400

    SEGGI_SENATO_UNINOMINALI = 74
    SEGGI_SENATO_PROPORZIONALI = 122
    SEGGI_SENATO_ALTRI = 4  # Valle d'Aosta + estero, non simulati per partito
    TOTALE_SENATO = 200

    def _raggruppa_per_coalizione(
        self, percentuali: dict[str, float], coalizioni: dict[str, str] | None
    ) -> tuple[dict[str, float], dict[str, str]]:
        """Ritorna (voti totali per gruppo, mappa partito -> gruppo). Un
        partito senza coalizione dichiarata forma un gruppo a sé (prefisso
        __solo__, mai un vero nome di coalizione, per evitare collisioni)."""
        coalizioni = coalizioni or {}
        voti_gruppo: dict[str, float] = {}
        mappa_gruppo: dict[str, str] = {}
        for partito, pct in percentuali.items():
            gruppo = coalizioni.get(partito) or f"__solo__{partito}"
            voti_gruppo[gruppo] = voti_gruppo.get(gruppo, 0.0) + pct
            mappa_gruppo[partito] = gruppo
        return voti_gruppo, mappa_gruppo

    def _liste_ammesse(
        self,
        percentuali: dict[str, float],
        mappa_gruppo: dict[str, str],
        voti_gruppo: dict[str, float],
    ) -> dict[str, float]:
        """Applica le soglie di sbarramento: una lista in coalizione
        partecipa al riparto solo se la SUA coalizione supera il 10% E la
        lista stessa supera il 3% (i voti di liste sotto al 3% restano
        "assorbiti" dalla coalizione ai fini della soglia di coalizione,
        ma non generano seggi propri); una lista non coalizzata partecipa
        solo se supera da sola il 3%."""
        ammessi = {}
        for partito, pct in percentuali.items():
            gruppo = mappa_gruppo[partito]
            in_coalizione = not gruppo.startswith("__solo__")
            if in_coalizione:
                if voti_gruppo[gruppo] >= self.SOGLIA_COALIZIONE and pct >= self.SOGLIA_LISTA_IN_COALIZIONE:
                    ammessi[partito] = pct
            elif pct >= self.SOGLIA_LISTA_SINGOLA:
                ammessi[partito] = pct
        return ammessi

    def _alloca_uninominali_per_gruppo(
        self, voti_gruppo: dict[str, float], seggi_totali: int
    ) -> dict[str, float]:
        """Distribuisce i seggi uninominali (maggioritari) tra i gruppi
        (coalizioni/liste singole) con la cube law. Restituisce valori
        frazionari: la conversione in interi avviene dopo, per gruppo,
        assieme alla ripartizione tra i partiti del gruppo."""
        pesi = {g: v**self.ESPONENTE_MAGGIORITARIO for g, v in voti_gruppo.items() if v > 0}
        totale_pesi = sum(pesi.values())
        if totale_pesi == 0:
            return {}
        return {g: seggi_totali * p / totale_pesi for g, p in pesi.items()}

    def _alloca_ramo(
        self,
        percentuali: dict[str, float],
        coalizioni: dict[str, str] | None,
        seggi_uninominali: int,
        seggi_proporzionali: int,
        ramo: str = "camera",
    ) -> dict[str, int]:
        voti_gruppo, mappa_gruppo = self._raggruppa_per_coalizione(percentuali, coalizioni)
        ammessi = self._liste_ammesse(percentuali, mappa_gruppo, voti_gruppo)
        if not ammessi:
            return {}

        seggi_proporzionali_per_partito = _hare_maggiori_resti(ammessi, seggi_proporzionali)

        seggi_uninominali_per_gruppo = self._alloca_uninominali_per_gruppo(voti_gruppo, seggi_uninominali)
        seggi_uninominali_per_partito = {p: 0 for p in ammessi}
        for gruppo, seggi_gruppo_float in seggi_uninominali_per_gruppo.items():
            partiti_del_gruppo = {p: ammessi[p] for p in ammessi if mappa_gruppo[p] == gruppo}
            if not partiti_del_gruppo:
                continue
            for p, s in _hare_maggiori_resti(partiti_del_gruppo, round(seggi_gruppo_float)).items():
                seggi_uninominali_per_partito[p] += s

        return {
            p: seggi_proporzionali_per_partito.get(p, 0) + seggi_uninominali_per_partito.get(p, 0)
            for p in ammessi
        }

    def alloca_seggi(
        self,
        percentuali_partiti: dict[str, float],
        coalizioni_partiti: dict[str, str] | None = None,
    ) -> RisultatoSimulazione:
        seggi_camera = self._alloca_ramo(
            percentuali_partiti, coalizioni_partiti,
            self.SEGGI_CAMERA_UNINOMINALI, self.SEGGI_CAMERA_PROPORZIONALI, "camera",
        )
        seggi_senato = self._alloca_ramo(
            percentuali_partiti, coalizioni_partiti,
            self.SEGGI_SENATO_UNINOMINALI, self.SEGGI_SENATO_PROPORZIONALI, "senato",
        )

        _, mappa_gruppo = self._raggruppa_per_coalizione(percentuali_partiti, coalizioni_partiti)

        seggi_camera_per_gruppo: dict[str, int] = {}
        for partito, seggi in seggi_camera.items():
            gruppo = mappa_gruppo[partito]
            seggi_camera_per_gruppo[gruppo] = seggi_camera_per_gruppo.get(gruppo, 0) + seggi

        gruppo_vincente = (
            max(seggi_camera_per_gruppo, key=seggi_camera_per_gruppo.get)
            if seggi_camera_per_gruppo
            else None
        )
        coalizione_vincente = gruppo_vincente.replace("__solo__", "") if gruppo_vincente else None
        maggioranza_assoluta = (
            seggi_camera_per_gruppo.get(gruppo_vincente, 0) > self.TOTALE_CAMERA / 2
            if gruppo_vincente
            else False
        )

        return RisultatoSimulazione(
            seggi_camera=seggi_camera,
            seggi_senato=seggi_senato,
            coalizione_vincente=coalizione_vincente,
            maggioranza_assoluta=maggioranza_assoluta,
            dettaglio={
                "seggi_camera_non_simulati_valle_aosta_estero": self.SEGGI_CAMERA_ALTRI,
                "seggi_senato_non_simulati_valle_aosta_estero": self.SEGGI_SENATO_ALTRI,
                "seggi_camera_per_coalizione": seggi_camera_per_gruppo,
            },
        )


class StabilicumLaw(RosatellumBisLaw):
    """Nuova legge elettorale (Stabilicum/"Melonellum"), approvata in via
    definitiva dalla Camera l'8 ottobre 2026: proporzionale con premio di
    maggioranza. Riusa raggruppamento in coalizioni e soglie del
    Rosatellum (3% liste, 10% coalizioni).

    Regole modellate:
    - tutti i seggi simulati (392 Camera, 196 Senato) sono proporzionali,
      senza collegi uninominali (restano 8 + 4 di Valle d'Aosta/estero);
    - premio alla lista/coalizione con almeno il 42% dei voti: +70 seggi
      Camera, +35 Senato, con tetto di 220 deputati e 113 senatori;
    - il premio scatta solo se il 42% è raggiunto in ENTRAMBE le Camere;
      qui i sondaggi sono nazionali, quindi la percentuale vale per
      entrambe. Sotto il 42%: proporzionale puro.

    ASSUNZIONI da verificare sul testo in Gazzetta Ufficiale:
    1. il premio è prelevato dagli stessi seggi proporzionali (totale
       fisso 400/200), gli altri gruppi si dividono i seggi restanti;
    2. riparto nazionale con quoziente naturale e maggiori resti;
    3. le liste in coalizione sotto il 3% non ottengono seggi propri
       (come nel Rosatellum), ma i loro voti contano per la coalizione
       (la norma "anticespugli" è stata eliminata);
    4. preferenze e capilista bloccati non influiscono sul riparto tra
       partiti; il vincolo del tetto non si applica a Estero/V. d'Aosta.
    """

    nome = "stabilicum"

    SOGLIA_PREMIO = 42.0

    SEGGI_CAMERA_UNINOMINALI = 0
    SEGGI_CAMERA_PROPORZIONALI = 392
    SEGGI_SENATO_UNINOMINALI = 0
    SEGGI_SENATO_PROPORZIONALI = 196

    PREMIO = {"camera": 70, "senato": 35}
    TETTO = {"camera": 220, "senato": 113}

    def _gruppo_premiato(self, voti_gruppo: dict[str, float]) -> str | None:
        candidati = {g: v for g, v in voti_gruppo.items() if v >= self.SOGLIA_PREMIO}
        return max(candidati, key=candidati.get) if candidati else None

    def _alloca_ramo(
        self,
        percentuali: dict[str, float],
        coalizioni: dict[str, str] | None,
        seggi_uninominali: int,
        seggi_proporzionali: int,
        ramo: str = "camera",
    ) -> dict[str, int]:
        voti_gruppo, mappa_gruppo = self._raggruppa_per_coalizione(percentuali, coalizioni)
        ammessi = self._liste_ammesse(percentuali, mappa_gruppo, voti_gruppo)
        if not ammessi:
            return {}

        gruppo_premiato = self._gruppo_premiato(voti_gruppo)
        puro = _hare_maggiori_resti(ammessi, seggi_proporzionali)
        if gruppo_premiato is None:
            return puro

        partiti_vincitori = {p: v for p, v in ammessi.items() if mappa_gruppo[p] == gruppo_premiato}
        if not partiti_vincitori:
            return puro

        seggi_puri = sum(puro[p] for p in partiti_vincitori)
        seggi_vincitore = max(seggi_puri, min(seggi_puri + self.PREMIO[ramo], self.TETTO[ramo]))

        altri = {p: v for p, v in ammessi.items() if p not in partiti_vincitori}
        if not altri:
            seggi_vincitore = seggi_proporzionali
        risultato = _hare_maggiori_resti(partiti_vincitori, seggi_vincitore)
        risultato.update(_hare_maggiori_resti(altri, seggi_proporzionali - seggi_vincitore))
        return risultato

    def alloca_seggi(
        self,
        percentuali_partiti: dict[str, float],
        coalizioni_partiti: dict[str, str] | None = None,
    ) -> RisultatoSimulazione:
        risultato = super().alloca_seggi(percentuali_partiti, coalizioni_partiti)
        voti_gruppo, _ = self._raggruppa_per_coalizione(percentuali_partiti, coalizioni_partiti)
        premiato = self._gruppo_premiato(voti_gruppo)
        risultato.dettaglio["premio_maggioranza"] = premiato is not None
        risultato.dettaglio["gruppo_premiato"] = premiato.replace("__solo__", "") if premiato else None
        return risultato


def get_electoral_law(nome: str) -> ElectoralLaw:
    """Factory: seleziona l'implementazione in base a elections.legge_elettorale."""
    registro: dict[str, type[ElectoralLaw]] = {
        "rosatellum_bis": RosatellumBisLaw,
        "stabilicum": StabilicumLaw,
    }
    if nome not in registro:
        raise ValueError(f"Legge elettorale sconosciuta: {nome}")
    return registro[nome]()
