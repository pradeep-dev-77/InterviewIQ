-- Safe to run more than once (IF NOT EXISTS). Flask's db.create_all() also creates missing tables.
CREATE DATABASE IF NOT EXISTS interview_ai CHARACTER SET utf8mb4;
USE interview_ai;

-- ---------------- Phase 1 ----------------
CREATE TABLE IF NOT EXISTS users (
  id            INT AUTO_INCREMENT PRIMARY KEY,
  name          VARCHAR(100) NOT NULL,
  email         VARCHAR(120) NOT NULL UNIQUE,
  password_hash VARCHAR(255) NOT NULL,
  created_at    DATETIME DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS interviews (
  id                 INT AUTO_INCREMENT PRIMARY KEY,
  user_id            INT NOT NULL,
  role               VARCHAR(100) NOT NULL,
  level              VARCHAR(20)  NOT NULL,
  interview_type     VARCHAR(30)  NOT NULL,      -- Technical / HR / Mixed / Resume / interview / aptitude / coding / communication
  language           VARCHAR(30)  NULL,
  time_limit_seconds INT          NULL,
  started_at         DATETIME     DEFAULT CURRENT_TIMESTAMP,
  config_json        TEXT         NULL,
  status             VARCHAR(20)  NOT NULL DEFAULT 'in_progress',
  overall_score      FLOAT NULL,
  created_at         DATETIME DEFAULT CURRENT_TIMESTAMP,
  completed_at       DATETIME NULL,
  FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
  INDEX idx_interviews_user (user_id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS questions (
  id            INT AUTO_INCREMENT PRIMARY KEY,
  interview_id  INT NOT NULL,
  order_no      INT NOT NULL,
  question_text TEXT NOT NULL,
  topic         VARCHAR(100) NOT NULL DEFAULT 'General',
  FOREIGN KEY (interview_id) REFERENCES interviews(id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS answers (
  id               INT AUTO_INCREMENT PRIMARY KEY,
  question_id      INT NOT NULL UNIQUE,
  answer_text      TEXT,
  score            FLOAT NOT NULL,
  correctness      FLOAT NOT NULL,
  relevance        FLOAT NOT NULL,
  completeness     FLOAT NOT NULL,
  explanation      FLOAT NOT NULL,
  feedback         TEXT,
  suggested_answer TEXT,
  created_at       DATETIME DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY (question_id) REFERENCES questions(id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS user_skills (
  id          INT AUTO_INCREMENT PRIMARY KEY,
  user_id     INT NOT NULL,
  skill_name  VARCHAR(100) NOT NULL,
  total_score FLOAT NOT NULL DEFAULT 0,
  attempts    INT NOT NULL DEFAULT 0,
  UNIQUE KEY uq_user_skill (user_id, skill_name),
  FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- ---------------- Phase 2 / 3 ----------------
CREATE TABLE IF NOT EXISTS password_resets (
  id         INT AUTO_INCREMENT PRIMARY KEY,
  user_id    INT NOT NULL,
  token_hash VARCHAR(64) NOT NULL UNIQUE,
  expires_at DATETIME NOT NULL,
  used       TINYINT(1) NOT NULL DEFAULT 0,
  created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
  INDEX idx_reset_user (user_id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS answer_analysis (
  id           INT AUTO_INCREMENT PRIMARY KEY,
  answer_id    INT NOT NULL UNIQUE,
  word_count   INT NOT NULL DEFAULT 0,
  filler_count INT NOT NULL DEFAULT 0,
  wpm          FLOAT NULL,
  pauses       INT NULL,
  duration_sec FLOAT NULL,
  data         TEXT NULL,
  FOREIGN KEY (answer_id) REFERENCES answers(id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS resumes (
  id           INT AUTO_INCREMENT PRIMARY KEY,
  user_id      INT NOT NULL,
  filename     VARCHAR(200) NOT NULL,
  text         MEDIUMTEXT NOT NULL,
  profile_json TEXT NULL,
  created_at   DATETIME DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
  INDEX idx_resume_user (user_id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS coding_problems (
  id                 INT AUTO_INCREMENT PRIMARY KEY,
  user_id            INT NOT NULL,
  interview_id       INT NULL,
  language           VARCHAR(30) NOT NULL DEFAULT 'Python',
  title              VARCHAR(200) NOT NULL,
  description        TEXT NOT NULL,
  level              VARCHAR(20) NOT NULL,
  topic              VARCHAR(100) NOT NULL DEFAULT 'General',
  function_name      VARCHAR(80) NOT NULL DEFAULT '',
  starter_code       TEXT NOT NULL,
  examples_json      TEXT NULL,
  constraints        TEXT NULL,
  tests_json         TEXT NOT NULL,
  sample_tests_json  MEDIUMTEXT NULL,
  hidden_tests_json  MEDIUMTEXT NULL,
  reference_solution TEXT NULL,
  time_limit_seconds INT NULL,
  started_at         DATETIME DEFAULT CURRENT_TIMESTAMP,
  created_at         DATETIME DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
  FOREIGN KEY (interview_id) REFERENCES interviews(id) ON DELETE CASCADE,
  INDEX idx_problem_user (user_id),
  INDEX idx_problem_interview (interview_id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS coding_submissions (
  id                 INT AUTO_INCREMENT PRIMARY KEY,
  problem_id         INT NOT NULL,
  interview_id       INT NULL,
  user_id            INT NOT NULL,
  language           VARCHAR(30) NOT NULL DEFAULT 'Python',
  code               TEXT NOT NULL,
  tests_passed       INT NULL,
  tests_total        INT NULL,
  score              FLOAT NOT NULL,
  time_taken_seconds INT NULL,
  feedback           TEXT NULL,
  result_json        MEDIUMTEXT NULL,
  created_at         DATETIME DEFAULT CURRENT_TIMESTAMP,
  FOREIGN KEY (problem_id) REFERENCES coding_problems(id) ON DELETE CASCADE,
  FOREIGN KEY (interview_id) REFERENCES interviews(id) ON DELETE CASCADE,
  FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
  INDEX idx_sub_user (user_id),
  INDEX idx_sub_interview (interview_id)
) ENGINE=InnoDB;

-- ---------------- Phase 4: Aptitude & Communication Rounds ----------------
CREATE TABLE IF NOT EXISTS aptitude_questions (
  id              INT AUTO_INCREMENT PRIMARY KEY,
  interview_id    INT NOT NULL,
  order_no        INT NOT NULL,
  question_text   TEXT NOT NULL,
  option_a        TEXT NOT NULL,
  option_b        TEXT NOT NULL,
  option_c        TEXT NOT NULL,
  option_d        TEXT NOT NULL,
  correct_option  VARCHAR(1) NOT NULL,
  selected_option VARCHAR(1) NULL,
  is_correct      TINYINT(1) NULL,
  explanation     TEXT NULL,
  skill           VARCHAR(100) NOT NULL DEFAULT 'General',
  FOREIGN KEY (interview_id) REFERENCES interviews(id) ON DELETE CASCADE,
  INDEX idx_apt_interview (interview_id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS communication_sections (
  id                 INT AUTO_INCREMENT PRIMARY KEY,
  interview_id       INT NOT NULL,
  section_key        VARCHAR(10) NOT NULL,
  section_title      VARCHAR(120) NOT NULL,
  prompt             TEXT NOT NULL,
  time_limit_seconds INT NOT NULL,
  transcript         TEXT NULL,
  duration_seconds   FLOAT NULL,
  started_at         DATETIME NULL,
  submitted_at       DATETIME NULL,
  score              FLOAT NULL,
  clarity            FLOAT NULL,
  relevance          FLOAT NULL,
  structure          FLOAT NULL,
  confidence         FLOAT NULL,
  vocabulary         FLOAT NULL,
  coherence          FLOAT NULL,
  feedback           TEXT NULL,
  metrics_json       TEXT NULL,
  FOREIGN KEY (interview_id) REFERENCES interviews(id) ON DELETE CASCADE,
  INDEX idx_comm_interview (interview_id)
) ENGINE=InnoDB;
