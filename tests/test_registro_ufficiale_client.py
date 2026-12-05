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

DETTAGLIO = """
<table>
<tr><td>Titolo del sondaggio</td><td>Sul caso De Gennaro e intenzioni di voto</td></tr>
<tr><td>Soggetto che ha realizzato il sondaggio</td><td>Only Numbers</td></tr>
<tr><td>Soggetto committente</td><td>RTI-Reti Televisive Italiane S.p.A.</td></tr>
<tr><td>Soggetto acquirente</td><td>RTI</td></tr>
<tr><td>Data o periodo in cui è stato realizzato il sondaggio - Da</td><td>25/11/2026</td></tr>
<tr><td>Data o periodo in cui è stato realizzato il sondaggio - A</td><td>26/11/2026</td></tr>
<tr><td>Mezzo(i) di comunicazione di massa sul quale(i) è stato pubblicato</td><td>Televisione</td></tr>
<tr><td>Data di pubblicazione o diffusione</td><td>27/11/2026</td></tr>
<tr><td>Estensione territoriale del sondaggio</td><td>Nazionale (totale Italia)</td></tr>
<tr><td>Rappresentatività del campione, inclusa l'indicazione del margine d'errore</td><td>+/- 3.5%</td></tr>
</table>
"""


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


def test_meta_dettaglio_con_etichette_lunghe():
    meta = meta_da_html(DETTAGLIO)
    assert meta["titolo"].startswith("Sul caso De Gennaro")
    assert meta["realizzatore"] == "Only Numbers"
    assert meta["committente"] == "RTI-Reti Televisive Italiane S.p.A."
    assert meta["data_da"] == "25/11/2026" and meta["data_a"] == "26/11/2026"
    assert meta["data_pubblicazione"] == "27/11/2026"
    assert meta["estensione"] == "Nazionale (totale Italia)"
    assert meta["margine_errore"] == "+/- 3.5%"


def test_e_nazionale():
    assert e_nazionale("Nazionale (totale Italia)")
    assert e_nazionale("totale Italia")
    assert not e_nazionale("Regione Campania")
    assert not e_nazionale("Comune di Roma")
    assert not e_nazionale("")
