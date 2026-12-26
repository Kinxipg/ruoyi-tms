-- ----------------------------------------------------------------------------
-- 若依 TMS：表单 Schema 平台（阶段二 v2 · P0）
-- 数据库：ry-vue   字符集：utf8mb4   MySQL 8
-- 执行：mysql --host=127.0.0.1 -P3307 -uroot -p123456 ry-vue < sql/tms_form_schema.sql
--
-- 定位：把「表单字段定义」从代码（assistant-service/schemas_data/*.yaml）搬进数据库，
--       新表单接入 = 管理端新增一个版本 + 发布，不改 Python 代码、不重启侧车。
--
-- 状态机：
--   draft   草稿：可编辑，不参与线上解析
--   gray    灰度：按 gray_ratio(%) 命中 userId 哈希，命中者用这个版本
--   online  线上：该 form_key 的默认版本（同一 form_key 同时只允许一个 online）
--   offline 下线：保留历史，不参与解析
--
-- 解析优先级（侧车 registry）：显式版本 pin > online > gray 命中 > YAML 文件兜底
-- ----------------------------------------------------------------------------

SET NAMES utf8mb4;

-- ----------------------------
-- 表单 Schema 版本表
-- ----------------------------
DROP TABLE IF EXISTS tms_form_schema;
CREATE TABLE tms_form_schema (
  schema_id     BIGINT       NOT NULL AUTO_INCREMENT COMMENT '主键',
  form_key      VARCHAR(32)  NOT NULL COMMENT '表单标识（driver/vehicle/order/supplier…）',
  form_title    VARCHAR(64)  DEFAULT NULL COMMENT '表单名称（取自 YAML title，便于列表展示）',
  version       INT          NOT NULL COMMENT '版本号，同一 form_key 内自增',
  status        VARCHAR(8)   NOT NULL DEFAULT 'draft' COMMENT '状态：draft/gray/online/offline',
  gray_ratio    INT          NOT NULL DEFAULT 0 COMMENT '灰度比例 0~100（status=gray 时生效）',
  yaml_content  MEDIUMTEXT   NOT NULL COMMENT 'YAML 正文（字段定义）',
  remark        VARCHAR(255) DEFAULT NULL COMMENT '变更说明',
  online_time   DATETIME     DEFAULT NULL COMMENT '发布时间',
  create_by     VARCHAR(64)  DEFAULT NULL COMMENT '创建人',
  create_time   DATETIME     DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  update_by     VARCHAR(64)  DEFAULT NULL COMMENT '更新人',
  update_time   DATETIME     DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  del_flag      CHAR(1)      NOT NULL DEFAULT '0' COMMENT '删除标志（0存在 2删除）',
  PRIMARY KEY (schema_id),
  UNIQUE KEY uk_form_version (form_key, version),
  KEY idx_form_status (form_key, status),
  KEY idx_status (status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='表单Schema版本表（阶段二 v2 表单填报平台）';
