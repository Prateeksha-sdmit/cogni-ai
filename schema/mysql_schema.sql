-- Cogni AI — MySQL schema (objective 1)
-- Run: mysql -u root -p < schema/mysql_schema.sql
-- The app creates the same tables with SQLAlchemy, so this file is the
-- reference DDL and the starting point for a manual setup.

CREATE DATABASE IF NOT EXISTS cogni_ai
  CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE cogni_ai;

CREATE TABLE IF NOT EXISTS categories (
  id INT AUTO_INCREMENT PRIMARY KEY,
  name VARCHAR(80) NOT NULL UNIQUE,
  slug VARCHAR(80) NOT NULL UNIQUE,
  description VARCHAR(255) NOT NULL DEFAULT '',
  keywords JSON NOT NULL
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS tools (
  id INT AUTO_INCREMENT PRIMARY KEY,
  name VARCHAR(120) NOT NULL UNIQUE,
  slug VARCHAR(120) NOT NULL UNIQUE,
  category_id INT NOT NULL,
  vendor VARCHAR(120) NOT NULL DEFAULT '',
  website_url VARCHAR(500) NOT NULL DEFAULT '',
  description TEXT NOT NULL,
  use_case VARCHAR(255) NOT NULL DEFAULT '',
  free_tier BOOLEAN NOT NULL DEFAULT TRUE,
  price_usd_month FLOAT NOT NULL DEFAULT 0,
  first_seen_at DATETIME NOT NULL,
  CONSTRAINT fk_tools_category FOREIGN KEY (category_id) REFERENCES categories (id),
  INDEX idx_tools_category (category_id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS tool_sources (
  id INT AUTO_INCREMENT PRIMARY KEY,
  tool_id INT NOT NULL,
  url VARCHAR(500) NOT NULL,
  source_type VARCHAR(40) NOT NULL DEFAULT 'website',
  title VARCHAR(255) NOT NULL DEFAULT '',
  added_at DATETIME NOT NULL,
  CONSTRAINT fk_sources_tool FOREIGN KEY (tool_id) REFERENCES tools (id) ON DELETE CASCADE,
  UNIQUE KEY uq_source_tool_url (tool_id, url)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS news_items (
  id INT AUTO_INCREMENT PRIMARY KEY,
  headline VARCHAR(500) NOT NULL,
  url VARCHAR(500) NOT NULL UNIQUE,
  source VARCHAR(120) NOT NULL DEFAULT '',
  raw_summary TEXT NOT NULL,
  published_at DATETIME NOT NULL,
  fetched_at DATETIME NOT NULL,
  INDEX idx_news_published (published_at)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS classifications (
  id INT AUTO_INCREMENT PRIMARY KEY,
  news_item_id INT NOT NULL UNIQUE,
  category_id INT NULL,
  tool_id INT NULL,
  tool_name_raw VARCHAR(120) NOT NULL DEFAULT '',
  kind VARCHAR(20) NOT NULL DEFAULT 'unrelated',
  confidence FLOAT NOT NULL DEFAULT 0,
  rationale TEXT NOT NULL,
  model VARCHAR(80) NOT NULL DEFAULT 'rules',
  created_at DATETIME NOT NULL,
  CONSTRAINT fk_class_news FOREIGN KEY (news_item_id) REFERENCES news_items (id) ON DELETE CASCADE,
  CONSTRAINT fk_class_category FOREIGN KEY (category_id) REFERENCES categories (id),
  CONSTRAINT fk_class_tool FOREIGN KEY (tool_id) REFERENCES tools (id),
  INDEX idx_class_kind (kind)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS tool_updates (
  id INT AUTO_INCREMENT PRIMARY KEY,
  tool_id INT NOT NULL,
  news_item_id INT NOT NULL,
  kind VARCHAR(20) NOT NULL DEFAULT 'update',
  summary TEXT NOT NULL,
  summary_model VARCHAR(80) NOT NULL DEFAULT 'rules',
  changes JSON NOT NULL,
  published_at DATETIME NOT NULL,
  created_at DATETIME NOT NULL,
  CONSTRAINT fk_updates_tool FOREIGN KEY (tool_id) REFERENCES tools (id) ON DELETE CASCADE,
  CONSTRAINT fk_updates_news FOREIGN KEY (news_item_id) REFERENCES news_items (id) ON DELETE CASCADE,
  INDEX idx_updates_tool (tool_id),
  INDEX idx_updates_published (published_at)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS users (
  id INT AUTO_INCREMENT PRIMARY KEY,
  name VARCHAR(120) NOT NULL,
  email VARCHAR(200) NOT NULL UNIQUE,
  password_hash VARCHAR(255) NULL,
  created_at DATETIME NOT NULL
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS user_interests (
  id INT AUTO_INCREMENT PRIMARY KEY,
  user_id INT NOT NULL,
  category_id INT NOT NULL,
  weight FLOAT NOT NULL DEFAULT 1,
  CONSTRAINT fk_interest_user FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE,
  CONSTRAINT fk_interest_category FOREIGN KEY (category_id) REFERENCES categories (id),
  UNIQUE KEY uq_interest_user_category (user_id, category_id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS briefings (
  id INT AUTO_INCREMENT PRIMARY KEY,
  user_id INT NOT NULL,
  created_at DATETIME NOT NULL,
  model VARCHAR(80) NOT NULL DEFAULT 'rules',
  markdown LONGTEXT NOT NULL,
  CONSTRAINT fk_briefing_user FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE,
  INDEX idx_briefing_user (user_id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS briefing_items (
  id INT AUTO_INCREMENT PRIMARY KEY,
  briefing_id INT NOT NULL,
  tool_id INT NOT NULL,
  update_id INT NOT NULL,
  position INT NOT NULL DEFAULT 0,
  score FLOAT NOT NULL DEFAULT 0,
  interest_score FLOAT NOT NULL DEFAULT 0,
  recency_score FLOAT NOT NULL DEFAULT 0,
  novelty_score FLOAT NOT NULL DEFAULT 0,
  summary TEXT NOT NULL,
  CONSTRAINT fk_item_briefing FOREIGN KEY (briefing_id) REFERENCES briefings (id) ON DELETE CASCADE,
  CONSTRAINT fk_item_tool FOREIGN KEY (tool_id) REFERENCES tools (id),
  CONSTRAINT fk_item_update FOREIGN KEY (update_id) REFERENCES tool_updates (id),
  INDEX idx_item_briefing (briefing_id)
) ENGINE=InnoDB;
