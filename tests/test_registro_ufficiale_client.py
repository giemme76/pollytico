"""Test delle parti pure del client del registro ufficiale, su HTML
modellato sulla struttura reale osservata dal cPanel il 5/12/2026."""

from __future__ import annotations

from datetime import date

from pollhub.crawler.registro_ufficiale_client import (
    e_nazionale,
    meta_da_html,
    paginazione_da_html,
    righe_da_html,
)

ELENCO = """
<form action="./ListaSondaggi.aspx?st=SONDAGGI" method="post">
<table><tr><td colspan="4"><span>Pagina 1 di 636 (8264 elementi)</span>
<input type="submit" name="ctl00$Contenuto$dgSondaggi_PaginaSuccessiva" value=" &gt; "/></td></tr>
<tr class="dispari"><td><div><input id="a" name="ctl00$Contenuto$dgSondaggi_Row1_DataInserimento" type="submit" value="03/12/2026"/></div></td>
<td><div><input name="ctl00$Contenuto$dgSondaggi_Row1_Realizzatore" type="submit" value="Istituto Piepoli"/></div></td>
<td><div><input name="ctl00$Contenuto$dgSondaggi_Row1_Committente" type="submit" value="Istituto Piepoli"/></div></td>
<td><div title="x"> Analisi per coalizione su Carlo Calenda </div></td></tr>
<tr><td><div><input name="ctl00$Contenuto$dgSondaggi_Row2_DataInserimento" type="submit" value="01/12/2026"/></div></td>
<td><div><input name="ctl00$Contenuto$dgSondaggi_Row2_Realizzatore" type="submit" value="SWG S.p.A."/></div></td>
<td><div><input name="ctl00$Contenuto$dgSondaggi_Row2_Committente" type="submit" value="La7"/></div></td>
<td><div>intenzioni di voto</div></td></tr>
<tr><td><div><input name="ctl00$Contenuto$dgSondaggi_Row3_DataInserimento" type="submit" value="data-non-valida"/></div></td></tr>
</table></form>
"""

def _campo(chiave: str, etichetta: str, valore: str) -> str:
    base = "ctl00_Contenuto_ucGestioneSondaggio_ucDatiSondaggioReadOnly_"
    return (
        f'<td><span id="{base}lbl{chiave}" class="label100pRO">{etichetta}</span>'
        f'<p id="{base}{chiave}" class="LabelRO">{valore}</p></td>'
    )


# Struttura reale della pagina di dettaglio (osservata il 5/12/2026): ogni
# cella ha etichetta (span) e valore (p); le due celle di una riga sono
# due campi diversi.
DETTAGLIO = "<table>" + "".join(
    f"<tr>{_campo(*sinistra)}{_campo(*destra)}</tr>"
    for sinistra, destra in [
        (
            ("Titolo", "Titolo del sondaggio", "intenzioni di voto"),
            ("Realizzatore", "Soggetto che ha realizzato il sondaggio", "SWG S.p.A."),
        ),
        (
            ("Committente", "Soggetto committente", "La7"),
            ("Acquirente", "Soggetto acquirente", "La7"),
        ),
        (
            ("DataRealizzazioneDa", "Data o periodo in cui è stato realizzato il sondaggio - Da", "25/11/2026"),
            ("DataRealizzazioneA", "Data o periodo in cui è stato realizzato il sondaggio - A", "30/11/2026"),
        ),
        (
            ("Mezzo_Comunic_massa", "Mezzo(i) di comunicazione di massa sul quale(i) è stato pubblicato", "La7"),
            ("Data_Pubblicazione", "Data di pubblicazione o diffusione", "30/11/2026"),
        ),
        (
            ("Popolazione_Riferimento", "Popolazione di riferimento", "italiana maggiorenne"),
            ("Estensione_Territoriale", "Estensione territoriale del sondaggio", "Italia"),
        ),
        (
            ("Metodo_Campionamento", "Metodo di campionamento, inclusa l'indicazione", "stratificato"),
            ("Campione_Intervistati", "Consistenza numerica del campione di intervistati", "1200 intervistati"),
        ),
        (
            ("Rappresentativa_Campione", "Rappresentatività del campione, inclusa l'indicazione del margine", "+/- 2.8%"),
            ("Metodo_Raccolta_Informazioni", "Metodo raccolta delle informazioni", "CAWI"),
        ),
    ]
) + "</table>"


def test_righe_elenco_ignora_righe_senza_data_valida():
    righe = righe_da_html(ELENCO)
    assert [(r.data_inserimento, r.realizzatore, r.committente, r.titolo) for r in righe] == [
        (date(2026, 12, 3), "Istituto Piepoli", "Istituto Piepoli", "Analisi per coalizione su Carlo Calenda"),
        (date(2026, 12, 1), "SWG S.p.A.", "La7", "intenzioni di voto"),
    ]
    assert righe[0].bottone == ("ctl00$Contenuto$dgSondaggi_Row1_DataInserimento", "03/12/2026")


def test_paginazione():
    assert paginazione_da_html(ELENCO) == (1, 636, 8264)
    assert paginazione_da_html("<p>niente</p>") is None


def test_meta_dettaglio_etichetta_e_valore_nella_stessa_cella():
    assert meta_da_html(DETTAGLIO) == {
        "titolo": "intenzioni di voto",
        "realizzatore": "SWG S.p.A.",
        "committente": "La7",
        "acquirente": "La7",
        "data_da": "25/11/2026",
        "data_a": "30/11/2026",
        "mezzo": "La7",
        "data_pubblicazione": "30/11/2026",
        "popolazione": "italiana maggiorenne",
        "estensione": "Italia",
        "campionamento": "stratificato",
        "campione": "1200 intervistati",
        "margine_errore": "+/- 2.8%",
        "raccolta": "CAWI",
    }


def test_e_nazionale():
    assert e_nazionale("Nazionale (totale Italia)")
    assert e_nazionale("totale Italia")
    assert not e_nazionale("Regione Campania")
    assert not e_nazionale("Comune di Roma")
    assert not e_nazionale("")
