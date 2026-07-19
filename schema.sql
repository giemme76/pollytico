-- ============================================================
-- PollHub Italia — Schema database (MySQL 8.0+)
-- ============================================================
-- Note:
--  - Tutte le tabelle usano InnoDB e utf8mb4.
--  - I timestamp usano TIMESTAMP con DEFAULT CURRENT_TIMESTAMP
--    per audit minimale (created_at/updated_at).
--  - raw_payload (JSON) conserva il dato grezzo del crawler per
--    permettere ricostruzioni senza dover ri-scrappare la fonte.
-- ============================================================

SET NAMES utf8mb4;
SET FOREIGN_KEY_CHECKS = 0;

-- ------------------------------------------------------------
-- 1. COALITIONS
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS coalitions (
    id            INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    nome          VARCHAR(100)  NOT NULL,
    sigla         VARCHAR(30)   NULL,
    colore        VARCHAR(7)    NULL,          -- es. #1E3A8A
    attivo        TINYINT(1)    NOT NULL DEFAULT 1,
    created_at    TIMESTAMP     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at    TIMESTAMP     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    UNIQUE KEY uq_coalitions_sigla (sigla)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ------------------------------------------------------------
-- 2. PARTIES
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS parties (
    id            INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    sigla         VARCHAR(20)   NOT NULL,      -- codice univoco es. FDI, PD, M5S
    nome          VARCHAR(150)  NOT NULL,      -- nome esteso ufficiale
    colore        VARCHAR(7)    NULL,
    coalizione_id INT UNSIGNED NULL,
    attivo        TINYINT(1)    NOT NULL DEFAULT 1,
    created_at    TIMESTAMP     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at    TIMESTAMP     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    UNIQUE KEY uq_parties_sigla (sigla),
    KEY idx_parties_coalizione (coalizione_id),
    CONSTRAINT fk_parties_coalizione FOREIGN KEY (coalizione_id)
        REFERENCES coalitions (id) ON DELETE SET NULL ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ------------------------------------------------------------
-- 3. PARTY ALIASES
--    Mappa qualunque variante testuale usata dagli istituti
--    (es. "Fratelli d'Italia", "FdI", "Fratelli") al party.sigla
--    univoco. Fondamentale per la normalizzazione (sez. 3.3).
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS party_aliases (
    id            INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    party_id      INT UNSIGNED NOT NULL,
    alias         VARCHAR(150) NOT NULL,
    alias_normalizzato VARCHAR(150) GENERATED ALWAYS AS
        (LOWER(TRIM(alias))) STORED,           -- per confronto case/space-insensitive
    fonte         VARCHAR(100) NULL,           -- es. nome istituto che usa questo alias
    created_at    TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uq_party_aliases_normalizzato (alias_normalizzato),
    KEY idx_party_aliases_party (party_id),
    CONSTRAINT fk_party_aliases_party FOREIGN KEY (party_id)
        REFERENCES parties (id) ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ------------------------------------------------------------
-- 4. POLLSTERS
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS pollsters (
    id            INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    nome          VARCHAR(100) NOT NULL,       -- es. SWG, Tecnè, Ipsos
    slug          VARCHAR(50)  NOT NULL,       -- identificatore crawler, es. "swg"
    sito          VARCHAR(255) NULL,
    affidabilita  DECIMAL(5,2) NULL,           -- 0.00–100.00, ricalcolata settimanalmente
    bias          DECIMAL(5,2) NULL,           -- scostamento medio firmato rispetto a risultati reali
    attivo        TINYINT(1)   NOT NULL DEFAULT 1,
    created_at    TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at    TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    UNIQUE KEY uq_pollsters_slug (slug)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ------------------------------------------------------------
-- 5. POLLS
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS polls (
    id                INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    pollster_id       INT UNSIGNED NOT NULL,
    data_rilevazione  DATE         NOT NULL,   -- ultimo giorno di raccolta dati
    data_pubblicazione DATE        NOT NULL,
    committente       VARCHAR(150) NULL,
    campione          INT UNSIGNED NULL,       -- numerosità campione
    metodo            VARCHAR(100) NULL,       -- CATI, CAWI, mista, ecc.
    fonte             VARCHAR(255) NULL,       -- nome/descrizione fonte
    url               VARCHAR(500) NULL,
    note              TEXT         NULL,
    indecisi          DECIMAL(5,2) NULL,       -- % indecisi dichiarata dall'istituto, quando nota
    affluenza         DECIMAL(5,2) NULL,       -- % affluenza attesa dichiarata dall'istituto, quando nota
    raw_payload       JSON         NULL,       -- dato grezzo del crawler/import
    stato             ENUM('attivo','duplicato','escluso') NOT NULL DEFAULT 'attivo',
    inserito_da       ENUM('crawler','manuale') NOT NULL DEFAULT 'crawler',
    created_at        TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at        TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    KEY idx_polls_pollster (pollster_id),
    KEY idx_polls_data_rilevazione (data_rilevazione),
    KEY idx_polls_stato (stato),
    CONSTRAINT fk_polls_pollster FOREIGN KEY (pollster_id)
        REFERENCES pollsters (id) ON DELETE RESTRICT ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ------------------------------------------------------------
-- 6. POLL_RESULTS
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS poll_results (
    id            BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    poll_id       INT UNSIGNED NOT NULL,
    party_id      INT UNSIGNED NOT NULL,
    percentuale   DECIMAL(5,2) NOT NULL,       -- es. 29.30
    created_at    TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uq_poll_results_poll_party (poll_id, party_id),
    KEY idx_poll_results_party (party_id),
    CONSTRAINT fk_poll_results_poll FOREIGN KEY (poll_id)
        REFERENCES polls (id) ON DELETE CASCADE ON UPDATE CASCADE,
    CONSTRAINT fk_poll_results_party FOREIGN KEY (party_id)
        REFERENCES parties (id) ON DELETE RESTRICT ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ------------------------------------------------------------
-- 7. ELECTIONS
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS elections (
    id            INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    nome          VARCHAR(150) NOT NULL,       -- es. "Elezioni politiche 2022"
    data          DATE         NOT NULL,
    tipo          ENUM('politiche','europee','regionali','comunali','referendum') NOT NULL,
    legge_elettorale VARCHAR(100) NULL,        -- riferimento al modulo ElectoralLaw usato
    created_at    TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    KEY idx_elections_data (data),
    KEY idx_elections_tipo (tipo)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ------------------------------------------------------------
-- 8. ELECTION_RESULTS
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS election_results (
    id            BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    election_id   INT UNSIGNED NOT NULL,
    party_id      INT UNSIGNED NOT NULL,
    percentuale   DECIMAL(5,2) NOT NULL,
    seggi_camera  INT UNSIGNED NULL,
    seggi_senato  INT UNSIGNED NULL,
    UNIQUE KEY uq_election_results_election_party (election_id, party_id),
    KEY idx_election_results_party (party_id),
    CONSTRAINT fk_election_results_election FOREIGN KEY (election_id)
        REFERENCES elections (id) ON DELETE CASCADE ON UPDATE CASCADE,
    CONSTRAINT fk_election_results_party FOREIGN KEY (party_id)
        REFERENCES parties (id) ON DELETE RESTRICT ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ------------------------------------------------------------
-- 9. AGGREGATE (ricalcolata ogni notte dal job di aggregazione)
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS aggregate (
    id            BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    party_id      INT UNSIGNED NOT NULL,
    data          DATE         NOT NULL,       -- giorno di riferimento dell'aggregato
    media         DECIMAL(5,2) NULL,
    media_pesata  DECIMAL(5,2) NULL,
    trend7        DECIMAL(5,2) NULL,           -- variazione su 7 giorni
    trend30       DECIMAL(5,2) NULL,
    trend90       DECIMAL(5,2) NULL,
    variazione    DECIMAL(5,2) NULL,           -- variazione vs aggregato precedente
    n_sondaggi    INT UNSIGNED NULL,           -- numero sondaggi usati nel calcolo
    created_at    TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uq_aggregate_party_data (party_id, data),
    KEY idx_aggregate_data (data),
    CONSTRAINT fk_aggregate_party FOREIGN KEY (party_id)
        REFERENCES parties (id) ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ------------------------------------------------------------
-- 10. CRAWLER_RUNS (log crawler / stato scheduler — sez. 13)
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS crawler_runs (
    id              BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    pollster_id     INT UNSIGNED NULL,         -- NULL = job globale (es. ricalcolo aggregati)
    tipo_job        VARCHAR(50)  NOT NULL,     -- 'crawler', 'aggregation', 'reliability'
    iniziato_il     TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    terminato_il    TIMESTAMP    NULL,
    stato           ENUM('in_corso','ok','errore') NOT NULL DEFAULT 'in_corso',
    nuovi_sondaggi  INT UNSIGNED NULL,
    messaggio       TEXT NULL,
    KEY idx_crawler_runs_pollster (pollster_id),
    KEY idx_crawler_runs_tipo (tipo_job),
    CONSTRAINT fk_crawler_runs_pollster FOREIGN KEY (pollster_id)
        REFERENCES pollsters (id) ON DELETE SET NULL ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ------------------------------------------------------------
-- 11. USERS & RUOLI (amministrazione — sez. 13)
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS users (
    id            INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    email         VARCHAR(255) NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    ruolo         ENUM('admin','editor') NOT NULL DEFAULT 'editor',
    attivo        TINYINT(1)   NOT NULL DEFAULT 1,
    created_at    TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at    TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    UNIQUE KEY uq_users_email (email)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ------------------------------------------------------------
-- 12. ALERTS (sez. 12)
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS alerts (
    id            INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    user_id       INT UNSIGNED NOT NULL,
    party_id      INT UNSIGNED NULL,           -- NULL se l'alert è su una coalizione
    coalizione_id INT UNSIGNED NULL,
    condizione    ENUM('maggiore','minore') NOT NULL,
    soglia        DECIMAL(5,2) NOT NULL,
    canale        ENUM('email','telegram','push') NOT NULL DEFAULT 'email',
    attivo        TINYINT(1)   NOT NULL DEFAULT 1,
    ultima_notifica TIMESTAMP  NULL,
    created_at    TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    KEY idx_alerts_user (user_id),
    KEY idx_alerts_party (party_id),
    KEY idx_alerts_coalizione (coalizione_id),
    CONSTRAINT fk_alerts_user FOREIGN KEY (user_id)
        REFERENCES users (id) ON DELETE CASCADE ON UPDATE CASCADE,
    CONSTRAINT fk_alerts_party FOREIGN KEY (party_id)
        REFERENCES parties (id) ON DELETE CASCADE ON UPDATE CASCADE,
    CONSTRAINT fk_alerts_coalizione FOREIGN KEY (coalizione_id)
        REFERENCES coalitions (id) ON DELETE CASCADE ON UPDATE CASCADE
    -- NOTA: qui ci andrebbe un CHECK per garantire che sia valorizzato
    -- ESATTAMENTE UNO tra party_id e coalizione_id (mai entrambi, mai
    -- nessuno dei due). Non è definito a livello di schema perché
    -- MariaDB (a differenza di MySQL vero) non permette un CHECK che
    -- referenzia colonne usate anche in una FOREIGN KEY della stessa
    -- tabella (errore 1901, note MDEV-25437 e correlate) — e la maggior
    -- parte degli hosting "MySQL" su cPanel è in realtà MariaDB. Il
    -- vincolo va quindi applicato lato applicazione, prima di ogni
    -- INSERT/UPDATE su questa tabella (vedi TODO in services/alerts.py
    -- quando quel modulo verrà implementato).
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

SET FOREIGN_KEY_CHECKS = 1;

-- ============================================================
-- Seed minimo: partiti principali con sigle univoche (sez. 3.3)
-- ============================================================
INSERT INTO coalitions (nome, sigla, colore) VALUES
    ('Centrodestra', 'CDX', '#0047AB'),
    ('Centrosinistra', 'CSX', '#E30613'),
    ('Terzo Polo', 'TP',  '#00A651'),
    ('Movimento 5 Stelle', 'M5S', '#FFC000')
ON DUPLICATE KEY UPDATE nome = VALUES(nome);

-- Nota sui raggruppamenti (aggiornati per riflettere gli schieramenti
-- 2026, non quelli del 2022): Azione e Italia Viva correvano insieme
-- come "Terzo Polo" alle politiche 2022, ma l'alleanza si è sciolta
-- subito dopo — oggi corrono ciascuno per conto proprio, quindi
-- coalizione_id è NULL per entrambi (compaiono come "Indipendenti").
-- Futuro Nazionale (FN, l'area ex FdI di Ignazio La Russa) non ha un
-- accordo con l'attuale centrodestra: anche per FN coalizione_id è
-- NULL, non 'CDX'. La coalizione "Terzo Polo" resta in `coalitions`
-- solo come riferimento storico per l'elezione 2022 (election_results
-- collega i partiti via party_id, non via coalizione_id, quindi questa
-- riassegnazione non tocca i dati elettorali già importati).
INSERT INTO parties (sigla, nome, colore, coalizione_id)
SELECT v.sigla, v.nome, v.colore, c.id
FROM (
    SELECT 'FDI'    AS sigla, 'Fratelli d''Italia'       AS nome, '#0047AB' AS colore, 'CDX' AS coal_sigla UNION ALL
    SELECT 'LEGA',   'Lega',                              '#217346', 'CDX' UNION ALL
    SELECT 'FI',     'Forza Italia',                      '#00AEEF', 'CDX' UNION ALL
    SELECT 'NM',     'Noi Moderati',                      '#8CC63F', 'CDX' UNION ALL
    SELECT 'PD',     'Partito Democratico',               '#E30613', 'CSX' UNION ALL
    SELECT 'AVS',    'Alleanza Verdi e Sinistra',         '#5A9B27', 'CSX' UNION ALL
    SELECT 'M5S',    'Movimento 5 Stelle',                '#FFC000', 'M5S' UNION ALL
    SELECT 'AZIONE', 'Azione',                            '#F0A500', NULL  UNION ALL
    SELECT 'IV',     'Italia Viva',                       '#FF6600', NULL  UNION ALL
    SELECT '+EU',    'Più Europa',                        '#FFB612', NULL  UNION ALL
    SELECT 'FN',     'Futuro Nazionale',                  '#003366', NULL  UNION ALL
    SELECT 'SCN',    'Sud chiama Nord',                   '#7B3F00', NULL
) v
LEFT JOIN coalitions c ON c.sigla = v.coal_sigla
ON DUPLICATE KEY UPDATE nome = VALUES(nome), coalizione_id = VALUES(coalizione_id);

-- Alias tipici usati dagli istituti (esempi, da estendere caso per caso)
INSERT INTO party_aliases (party_id, alias, fonte)
SELECT p.id, a.alias, NULL
FROM (
    SELECT 'FDI' AS sigla, 'Fratelli d''Italia' AS alias UNION ALL
    SELECT 'FDI', 'FdI' UNION ALL
    SELECT 'FDI', 'Fratelli' UNION ALL
    SELECT 'PD',  'Partito Democratico' UNION ALL
    SELECT 'PD',  'Pd' UNION ALL
    SELECT 'M5S', 'MoVimento 5 Stelle' UNION ALL
    SELECT 'M5S', 'M5s' UNION ALL
    SELECT 'LEGA','Lega Salvini Premier' UNION ALL
    SELECT 'FI',  'Forza Italia - Berlusconi' UNION ALL
    -- alias = intestazioni di colonna della tabella sondaggi su Wikipedia
    -- (vedi pollhub/crawler/wikipedia_source.py), necessari perché il
    -- crawler normalizza SOLO tramite party_aliases, mai per euristica.
    SELECT 'PD',     'PD' UNION ALL
    SELECT 'M5S',    'M5S' UNION ALL
    SELECT 'LEGA',   'Lega' UNION ALL
    SELECT 'FI',     'FI' UNION ALL
    SELECT 'AZIONE', 'A' UNION ALL
    SELECT 'IV',     'IV' UNION ALL
    SELECT 'AVS',    'AVS' UNION ALL
    SELECT '+EU',    '+E' UNION ALL
    SELECT 'NM',     'NM' UNION ALL
    SELECT 'FN',     'FN' UNION ALL
    SELECT 'SCN',    'ScN'
) a
JOIN parties p ON p.sigla = a.sigla
ON DUPLICATE KEY UPDATE fonte = VALUES(fonte);

-- Alias in forma "prosa" (nome per esteso, come scritto in un articolo,
-- non intestazione di tabella): servono al parser di
-- pollhub/crawler/youtrend_supermedia.py, che legge testo discorsivo
-- invece di celle di una tabella Wikipedia.
INSERT INTO party_aliases (party_id, alias, fonte)
SELECT p.id, a.alias, 'youtrend_supermedia'
FROM (
    SELECT 'FI'     AS sigla, 'Forza Italia'             AS alias UNION ALL
    SELECT 'AVS',    'Alleanza Verdi Sinistra' UNION ALL
    SELECT 'AVS',    'Alleanza Verdi e Sinistra' UNION ALL
    SELECT 'FN',     'Futuro Nazionale' UNION ALL
    SELECT 'AZIONE', 'Azione' UNION ALL
    SELECT 'IV',     'Italia Viva' UNION ALL
    SELECT '+EU',    '+Europa' UNION ALL
    SELECT 'NM',     'Noi Moderati' UNION ALL
    SELECT 'SCN',    'Sud Chiama Nord' UNION ALL
    SELECT 'SCN',    'Sud chiama Nord'
) a
JOIN parties p ON p.sigla = a.sigla
ON DUPLICATE KEY UPDATE fonte = VALUES(fonte);

-- Istituti di sondaggio: gli slug devono corrispondere esattamente alle
-- chiavi di REGISTRO_CRAWLER (pollhub/crawler/__init__.py), altrimenti
-- job_controlla_nuovi_sondaggi non trova nessun crawler da eseguire per
-- quell'istituto e lo salta silenziosamente.
INSERT INTO pollsters (nome, slug, attivo) VALUES
    ('SWG', 'swg', 1),
    ('Tecnè', 'tecne', 1),
    ('Ipsos', 'ipsos', 1),
    ('EMG', 'emg', 1),
    ('Euromedia', 'euromedia', 1),
    ('Quorum', 'quorum', 1),
    ('Demopolis', 'demopolis', 1),
    ('Noto', 'noto', 1),
    ('YouTrend', 'youtrend', 1),
    ('YouTrend/AGI - Supermedia', 'youtrend_supermedia', 1)
ON DUPLICATE KEY UPDATE nome = VALUES(nome);
