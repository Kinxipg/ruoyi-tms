-- ----------------------------------------------------------------------------
-- 若依 TMS：运单状态流转日志（时间轴）
-- 数据库：ry-vue   字符集：utf8mb4   MySQL 8
-- 执行：mysql --host=127.0.0.1 -P3307 -uroot -p123456 ry-vue < sql/tms_shipment_log.sql
-- 说明：该表只追加不修改，用于审计运单生命周期（创建/接单/派车/提货/回单/审核）；
--       log_id 自增即时间顺序，按 (shipment_id, log_id) 建索引供时间轴查询。
-- ----------------------------------------------------------------------------

SET NAMES utf8mb4;

-- ----------------------------
-- 运单状态流转日志
-- ----------------------------
DROP TABLE IF EXISTS tms_shipment_log;
CREATE TABLE tms_shipment_log (
  log_id        BIGINT       NOT NULL AUTO_INCREMENT COMMENT '日志ID',
  shipment_id   BIGINT       NOT NULL COMMENT '运单ID',
  shipment_no   VARCHAR(32)  DEFAULT NULL COMMENT '运单号',
  action        VARCHAR(32)  NOT NULL COMMENT '动作：create/accept/assign/pickup/pod/pod_audit',
  from_status   VARCHAR(4)   DEFAULT NULL COMMENT '变更前状态',
  to_status     VARCHAR(4)   DEFAULT NULL COMMENT '变更后状态',
  content       VARCHAR(500) DEFAULT NULL COMMENT '操作说明（中文，含关键业务数据快照）',
  operator      VARCHAR(64)  DEFAULT NULL COMMENT '操作人',
  create_time   DATETIME     DEFAULT CURRENT_TIMESTAMP COMMENT '操作时间',
  PRIMARY KEY (log_id),
  KEY idx_shipment (shipment_id, log_id),
  KEY idx_no (shipment_no)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='运单状态流转日志表';

-- ----------------------------
-- 运单表补充索引（列表按承运商+状态、按创建时间过滤）
-- 如已存在可跳过：先执行 SHOW INDEX FROM tms_shipment; 确认后再执行本段
-- ----------------------------
ALTER TABLE tms_shipment ADD INDEX idx_carrier_status (carrier_id, status);
ALTER TABLE tms_shipment ADD INDEX idx_create_time (create_time);
