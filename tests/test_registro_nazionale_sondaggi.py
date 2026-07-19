"""Test per il parsing del CSV del registro nazionale dei sondaggi
(pollhub/crawler/registro_nazionale_sondaggi.py), in particolare per
l'estrazione di indecisi/affluenza dal campo di testo libero `text`
(costruita e verificata in questa sessione contro il CSV reale di
Demopolis: "Indecisi: 17%" / "Affluenza: 66%")."""

from __future__ import annotations

import pytest

from pollhub.crawler.registro_nazionale_sondaggi import (
    SOGLIA_MINIMA_PARTITI,
    _estrai_indecisi_affluenza,
    _numero,
    _parse_data_italiana,
    estrai_sondaggi,
)

_INTESTAZIONE = (
    "Row,Data Inserimento,Realizzatore,Committente,Titolo,text,domanda,"
    "national_poll_rationale,national_poll,FdI,PD,M5S,Lega,FI,AVS\n"
)


def _riga_csv(
    realizzatore: str = "Demopolis",
    data: str = "30/06/2026",
    text: str = "",
    national_poll: str = "1",
    percentuali: str = "29,22,15,9,8,4",
) -> str:
    return (
        f"1,{data},{realizzatore},Committente Test,Titolo Test,\"{text}\",Domanda test,"
        f"ok,{national_poll},{percentuali}\n"
    )


class TestParseDataItaliana:
    def test_data_valida(self):
        assert _parse_data_italiana("30/06/2026").isoformat() == "2026-06-30"

    @pytest.mark.parametrize("testo", ["", "non una data", "2026-06-30", "30/13/2026"])
    def test_data_non_valida_restituisce_none(self, testo):
        assert _parse_data_italiana(testo) is None


class TestNumero:
    def test_virgola_come_separatore_decimale(self):
        assert _numero("17,5") == pytest.approx(17.5)

    def test_punto_come_separatore_decimale(self):
        assert _numero("17.5") == pytest.approx(17.5)

    @pytest.mark.parametrize("testo", ["", None, "non un numero"])
    def test_testo_vuoto_o_invalido_restituisce_none(self, testo):
        assert _numero(testo) is None


class TestEstraiIndecisiAffluenza:
    def test_demopolis_estrae_entrambi_i_valori(self):
        testo = "Sondaggio Demopolis. Indecisi: 17%. Affluenza: 66%."
        indecisi, affluenza = _estrai_indecisi_affluenza("Demopolis", testo)
        assert indecisi == pytest.approx(17.0)
        assert affluenza == pytest.approx(66.0)

    def test_case_insensitive_sul_nome_istituto(self):
        # Il CSV reale ha visto sia "Demopolis" sia varianti di
        # maiuscole/minuscole: il match deve ignorare il case.
        indecisi, affluenza = _estrai_indecisi_affluenza(
            "DEMOPOLIS SRL", "indecisi: 18% - affluenza: 62%"
        )
        assert indecisi == pytest.approx(18.0)
        assert affluenza == pytest.approx(62.0)

    def test_altro_istituto_non_estrae_nulla(self):
        # Estrazione volutamente ristretta a Demopolis (unico formato
        # verificato): altri istituti devono restare None anche se il
        # testo contenesse per caso pattern simili.
        testo = "Indecisi: 20%. Affluenza: 70%."
        indecisi, affluenza = _estrai_indecisi_affluenza("SWG", testo)
        assert indecisi is None
        assert affluenza is None

    def test_testo_senza_i_dati_restituisce_none(self):
        indecisi, affluenza = _estrai_indecisi_affluenza("Demopolis", "Nessun dato qui.")
        assert indecisi is None
        assert affluenza is None

    def test_testo_vuoto_non_solleva_eccezioni(self):
        assert _estrai_indecisi_affluenza("Demopolis", "") == (None, None)


class TestEstraiSondaggi:
    def test_riga_valida_con_indecisi_affluenza(self):
        csv_testo = _INTESTAZIONE + _riga_csv(
            text="Indecisi: 17%. Affluenza: 66%."
        )
        righe = estrai_sondaggi(csv_testo)
        assert len(righe) == 1
        riga = righe[0]
        assert riga.realizzatore == "Demopolis"
        assert riga.indecisi == pytest.approx(17.0)
        assert riga.affluenza == pytest.approx(66.0)
        assert len(riga.risultati) == 6

    def test_riga_non_marcata_come_national_poll_viene_scartata(self):
        csv_testo = _INTESTAZIONE + _riga_csv(national_poll="0")
        assert estrai_sondaggi(csv_testo) == []

    def test_riga_senza_data_valida_viene_scartata(self):
        csv_testo = _INTESTAZIONE + _riga_csv(data="non-una-data")
        assert estrai_sondaggi(csv_testo) == []

    def test_riga_senza_realizzatore_viene_scartata(self):
        csv_testo = _INTESTAZIONE + _riga_csv(realizzatore="")
        assert estrai_sondaggi(csv_testo) == []

    def test_riga_sotto_soglia_minima_partiti_viene_scartata(self):
        # Meno partiti riconosciuti della soglia minima (protezione
        # contro righe CSV vuote/sfasate prodotte dall'LLM a monte).
        percentuali_insufficienti = ",".join(["1"] * (SOGLIA_MINIMA_PARTITI - 1))
        percentuali_insufficienti += "," * (6 - (SOGLIA_MINIMA_PARTITI - 1))
        csv_testo = _INTESTAZIONE + _riga_csv(percentuali=percentuali_insufficienti)
        assert estrai_sondaggi(csv_testo) == []

    def test_altro_istituto_non_ha_indecisi_affluenza_anche_se_nel_testo(self):
        csv_testo = _INTESTAZIONE + _riga_csv(
            realizzatore="SWG", text="Indecisi: 20%. Affluenza: 70%."
        )
        righe = estrai_sondaggi(csv_testo)
        assert len(righe) == 1
        assert righe[0].indecisi is None
        assert righe[0].affluenza is None
