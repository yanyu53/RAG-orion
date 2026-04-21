-- Orion RAG MySQL 初始化脚本（Navicat 直接执行）
CREATE DATABASE IF NOT EXISTS `orion_rag`
  DEFAULT CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

USE `orion_rag`;

CREATE TABLE IF NOT EXISTS `chat_history` (
  `session_id` VARCHAR(191) NOT NULL,
  `messages_json` LONGTEXT NOT NULL,
  `updated_at` TIMESTAMP NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (`session_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `workflow_defs` (
  `name` VARCHAR(191) NOT NULL,
  `payload_json` LONGTEXT NOT NULL,
  `updated_at` TIMESTAMP NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (`name`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS `knowledge_documents` (
  `source` VARCHAR(255) NOT NULL,
  `name` VARCHAR(255) NOT NULL,
  `source_tag` VARCHAR(128) DEFAULT NULL,
  `size_bytes` BIGINT DEFAULT 0,
  `status` VARCHAR(64) DEFAULT 'parsed',
  `imported_at` VARCHAR(64) NOT NULL,
  `preview` LONGTEXT,
  PRIMARY KEY (`source`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
