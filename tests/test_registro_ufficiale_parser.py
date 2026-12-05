"""Test del parser a regole dei PDF del registro ufficiale. I testi sono
quelli reali osservati (Only Numbers: PDF estratto con pypdf; gli altri:
testi di risposta degli istituti)."""

from __future__ import annotations

import pytest

from pollhub.crawler.registro_ufficiale_parser import analizza_pdf, estrai_blocchi, parse_risposta

PDF_ONLY_NUMBERS = """Presidenza Del Consiglio Dei Ministri
Dipartimento per l'Informazione e l'Editoria


Titolo:
Sul caso De Gennaro e intenzioni di voto

Realizzatore:
Only Numbers

Metodo di campionamento:
Campione casuale nazionale rappresentativo della popolazione italiana
Pagina 1 di
3
maggiorenne secondo genere, età, livello di scolarità, area geografica di
residenza, dimensione del comune di residenza

Domanda:
INTENZIONI DI VOTO

Risposta:
FRATELLI D'ITALIA-GIORGIA MELONI 27,8
PARTITO DEMOCRATICO-PSE-SOCIALISTI & DEMOCRATICI 20,5
MOVIMENTO 5 STELLE-2050-#PACE 12,3
FORZA ITALIA-BERLUSCONI PRESIDENTE-PPE 7,7
FUTURO NAZIONALE VANNACCI 6,6
ALLEANZA VERDI E SINISTRA-EUROPA VERDE-SINISTRA ITALIANA 6,4
LEGA-ITALIA FEDERALE 6,3
AZIONE - IL CENTRO 3,1
CASA RIFORMISTA-ITALIA VIVA-RENZI 2,4
+EUROPA 1,2
NOI MODERATI 1,0
PROGETTO CIVICO 1,0
SUD CHIAMA NORD 0,8
PIU' UNO 0,5
Altri 2,4
INDECISI - ASTENSIONE 41,4

Domanda:
Dopo il suicidio dell'ex capo della Polizia, Gianni De Gennero, crede che la
giustizia italiana possa ancora arrivare a una verità definitiva?

Risposta:
Pagina 2 di
3
Sì 25,3
No 52,7
Non sa / non risponde 22,0

Pagina 3 di
3
"""


def _valori(esito):
    return {r.nome_partito_raw: r.percentuale for r in esito.risultati}


def test_only_numbers_pdf_reale():
    esito = analizza_pdf(PDF_ONLY_NUMBERS)
    assert esito.stato == "ok", esito.motivo
    v = _valori(esito)
    assert v == {
        "FDI": 27.8, "PD": 20.5, "M5S": 12.3, "FI": 7.7, "FN": 6.6, "AVS": 6.4,
        "LEGA": 6.3, "AZIONE": 3.1, "IV": 2.4, "+EU": 1.2, "NM": 1.0, "SCN": 0.8,
    }
    assert esito.somma_liste == 100.0  # indecisi esclusi, "Progetto civico"/"Piu' uno"/"Altri" contati


def test_il_pie_di_pagina_non_viene_letto_come_valore():
    blocchi = estrai_blocchi(PDF_ONLY_NUMBERS)
    assert len(blocchi) == 2
    assert "Pagina" not in blocchi[1][1]


def test_swg_con_righe_di_coalizione_escluse():
    testo = """Domanda:
Se alle prossime elezioni politiche i partiti si presentassero nelle seguenti coalizioni, quale partito voterebbe più probabilmente?

Risposta:
Coalizione Centrosinistra 44,9
P. DEMOCRATICO 20,8
MOV. 5 STELLE 12,6
VERDI-SINISTRA 6,2
ITALIA VIVA–C.RIF. 2,2
+EUROPA 1,2
ALTRI CSX 1,9
Coalizione Centrodestra 44,0
FRATELLI D'ITALIA 28,9
FORZA ITALIA 7,3
LEGA 5,7
SUD CHIAMA NORD 1,1
NOI MODERATI 1,0
FUTURO NAZIONALE 5,5
AZIONE con SPAZIO PUBBLICO 3,2
ALTRE LISTE 2,4"""
    esito = analizza_pdf(testo)
    assert esito.stato == "ok", esito.motivo
    v = _valori(esito)
    assert v["PD"] == 20.8 and v["FDI"] == 28.9 and v["AVS"] == 6.2 and v["AZIONE"] == 3.2
    assert esito.somma_liste == 100.0  # le due coalizioni (44,9 e 44,0) non sono sommate


def test_lab21_ordine_crescente_e_righe_vuote():
    testo = """Domanda:
INTENZIONI DI VOTO AI PARTITI

Risposta:
Altri partiti 2,5

Noi Moderati 0,9
Partito Liberaldemocratico 1
Più Europa 1,1
Progetto Civico Italia 1,2
Sud Chiama Nord - Sindaci d'Italia 1,6
Italia Viva 2,5
Azione 3,1
Lega Italia Federale 5,6
Alleanza Verdi Sinistra 5,7
Forza Italia 6,8
Futuro Nazionale 7
Movimento 5 Stelle 12,9
Partito Democratico 20,1
Fratelli d’Italia 28"""
    esito = analizza_pdf(testo)
    assert esito.stato == "ok", esito.motivo
    v = _valori(esito)
    assert v["FDI"] == 28.0 and v["PD"] == 20.1 and v["+EU"] == 1.1 and v["SCN"] == 1.6
    assert "Partito Liberaldemocratico" not in {r.etichetta for r in esito.righe if r.tipo == "partito"}


def test_valori_con_percentuale_e_variazione_tra_parentesi():
    testo = """Domanda:
INTENZIONI DI VOTO

Risposta:
Fratelli d'Italia 28
Lega Salvini Presidente 5
Forza Italia Berlusconi 7,5 (+0,5)
Noi Moderati 1,5
PD Partito Democratico 20 (-0,5)
Alleanza Verdi Sinistra 6,5
+Europa 1,5
Movimento 5 Stelle 13
Italia Viva 2,5
Azione 3
Futuro Nazionale Vannacci 6,5
Altri partiti 5,0"""
    esito = analizza_pdf(testo)
    assert esito.stato == "ok", esito.motivo
    v = _valori(esito)
    assert v["FI"] == 7.5 and v["PD"] == 20.0 and v["LEGA"] == 5.0


def test_tabella_con_etichetta_e_valore_su_righe_separate():
    testo = """Domanda:
Se si votasse oggi, per quale lista voterebbe alla Camera dei Deputati?

Risposta:
(stima % su dichiarazioni valide)
FRATELLI D'ITALIA
26,7
FORZA ITALIA
6,3
LEGA
5,6
FUTURO NAZIONALE
7,9
PARTITO DEMOCRATICO
19,9
MOVIMENTO 5 STELLE
14,9
ALLEANZA VERDI - SINISTRA
6,3
+EUROPA
1,8
ITALIA VIVA
2,0
AZIONE
3,0
NOI MODERATI
0,8
altre liste
4,8
Totale
100,0
indecisi/astensione/bianche/nulle
40,8"""
    esito = analizza_pdf(testo)
    assert esito.stato == "ok", esito.motivo
    assert _valori(esito)["FDI"] == 26.7
    assert esito.somma_liste == 100.0  # "Totale 100,0" e indecisi esclusi


def test_etichetta_spezzata_su_due_righe():
    testo = """Domanda:
INTENZIONI DI VOTO

Risposta:
FRATELLI D'ITALIA 28,0
PARTITO DEMOCRATICO 20,0
MOVIMENTO 5 STELLE 12,0
FORZA ITALIA 7,5
LEGA 6,0
ALLEANZA VERDI E SINISTRA-EUROPA VERDE-
SINISTRA ITALIANA 6,5
FUTURO NAZIONALE 6,0
AZIONE 3,0
ITALIA VIVA 2,5
Altri 8,5"""
    esito = analizza_pdf(testo)
    assert esito.stato == "ok", esito.motivo
    assert _valori(esito)["AVS"] == 6.5


class TestControlliDiQualita:
    def test_somma_fuori_range_va_da_controllare(self):
        testo = "Domanda:\nINTENZIONI DI VOTO\n\nRisposta:\nFratelli d'Italia 28\nPD 20\nM5S 12\nForza Italia 7\nLega 6\n"
        esito = analizza_pdf(testo)
        assert esito.stato == "da_controllare"
        assert "somma" in esito.motivo

    def test_partito_principale_mancante(self):
        testo = (
            "Domanda:\nINTENZIONI DI VOTO\n\nRisposta:\nFratelli d'Italia 30\nPartito Democratico 25\n"
            "Movimento 5 Stelle 15\nLega 10\nAltri 20\n"
        )
        esito = analizza_pdf(testo)
        assert esito.stato == "da_controllare"
        assert "FI" in esito.motivo

    def test_sondaggio_senza_intenzioni_di_voto(self):
        testo = "Domanda:\nCrede nella giustizia?\n\nRisposta:\nSì 40\nNo 60\n"
        assert analizza_pdf(testo).stato == "non_intenzioni_di_voto"

    def test_partito_letto_due_volte(self):
        testo = (
            "Domanda:\nINTENZIONI DI VOTO\n\nRisposta:\nFratelli d'Italia 28\nFratelli d'Italia 28\n"
            "Partito Democratico 20\nMovimento 5 Stelle 12\nForza Italia 7\nLega 5\n"
        )
        esito = analizza_pdf(testo)
        assert esito.stato == "da_controllare"
        assert "piu' volte" in esito.motivo


def test_parse_risposta_non_assegna_numeri_a_testo_di_intestazione():
    righe, scartati = parse_risposta("(stima % su dichiarazioni valide)\nFRATELLI D'ITALIA 26,7")
    assert [(r.sigla, r.valore) for r in righe] == [("FDI", 26.7)]
    assert any("stima" in t for t in scartati)
