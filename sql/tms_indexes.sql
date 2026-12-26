-- ----------------------------------------------------------------------------
-- 若依 TMS：缺失索引补充脚本（对应审计报告 P2-03）
-- 数据库：ry-vue   字符集：utf8mb4    MySQL 8（本机实际 9.x 均支持 ADD INDEX）
--
-- 用法（重要）：
--   1. 本文件不会自动判重，执行前请先逐表复核：
--        SHOW INDEX FROM tms_driver;
--        SHOW INDEX FROM tms_shipment;
--        SHOW INDEX FROM tms_order;
--        SHOW INDEX FROM tms_pod_record;
--      已存在同名索引（或已有同列前缀索引可覆盖）时，跳过对应那一行。
--   2. 建议在业务低峰期执行，大表 ADD INDEX 会持有元数据锁。
--   3. 执行示例：
--        mysql --host=127.0.0.1 -P3307 -uroot -p123456 ry-vue < sql/tms_indexes.sql
--
-- 说明：
--   * 本文件只包含"确实缺失"的索引；已被 tms_schema.sql 建表语句或
--     sql/tms_shipment_log.sql 覆盖的索引，统一列在文末"已存在/无需执行"清单里，不重复执行。
--   * 与 sql/tms_shipment_log.sql 不重复：该文件已给 tms_shipment 加过
--     idx_carrier_status(carrier_id, status) 与 idx_create_time(create_time)，此处不再写。
-- ----------------------------------------------------------------------------

SET NAMES utf8mb4;

-- ----------------------------
-- 1、tms_driver：默认车辆反向查询（countDriverByVehicleId / clearDefaultVehicle 用 default_vehicle_id 过滤）
--    注：TmsDriverServiceImpl.deleteDriverByIds 已改为按 driver_id 清理（走主键），
--        该索引服务于"车辆删除"场景，仍需补齐。
-- ----------------------------
ALTER TABLE tms_driver ADD INDEX idx_driver_default_vehicle (default_vehicle_id);

-- ----------------------------
-- 2、tms_shipment：司机 / 车辆维度的运单查询（司机、车辆删除前的引用校验）
-- ----------------------------
ALTER TABLE tms_shipment ADD INDEX idx_shipment_driver (driver_id);
ALTER TABLE tms_shipment ADD INDEX idx_shipment_vehicle (vehicle_id);

-- ----------------------------
-- 3、tms_order：按创建时间排序/范围过滤
--    （dispatch_status 已有 idx_order_dispatch 覆盖，见文末清单）
-- ----------------------------
ALTER TABLE tms_order ADD INDEX idx_order_create_time (create_time);

-- ----------------------------
-- 4、tms_pod_record：回单审核列表按审核状态过滤（selectPodVo）
--    审计报告建议带 del_flag，如需完全对齐可改为 (audit_status, del_flag)
-- ----------------------------
ALTER TABLE tms_pod_record ADD INDEX idx_pod_audit (audit_status);


-- ============================================================================
-- 以下条目"无需执行"——仅作核对清单保留，切勿重复执行
-- ============================================================================
--
-- 【已由 sql/tms_shipment_log.sql 建立】
--   tms_shipment  idx_carrier_status (carrier_id, status)
--   tms_shipment  idx_create_time (create_time)
--
-- 【已由 sql/tms_schema.sql 建表语句自带】
--   tms_shipment_load  idx_load_shipment (shipment_id)
--   tms_shipment_load  idx_load_order (order_id)
--   tms_shipment_load  idx_load_detail (order_detail_id)
--   tms_order_detail   idx_detail_order (order_id)
--   tms_order          idx_order_dispatch (dispatch_status)  -- 已覆盖 idx_order_status 的需求
--   tms_pod_record     uk_pod_shipment (shipment_id)          -- 唯一键已覆盖 idx_pod_shipment 的需求
--
-- 【tms_shipment_log】
--   该表在 sql/tms_shipment_log.sql 中已自带 idx_shipment(shipment_id, log_id)、idx_no(shipment_no)，跳过。
--
-- 【可选加强项（执行前务必先查重复数据，失败会中断）】
--   -- 复合索引：列表页按 承运商+状态+未删除 过滤并按 shipment_id 倒序
--   -- ALTER TABLE tms_shipment ADD INDEX idx_shipment_carrier_status (carrier_id, status, del_flag);
--   -- 明细配载的唯一性约束（需先确认不存在重复装载行）：
--   -- SELECT shipment_id, order_detail_id, COUNT(1) c FROM tms_shipment_load
--   --  GROUP BY shipment_id, order_detail_id HAVING c > 1;
--   -- ALTER TABLE tms_shipment_load ADD UNIQUE KEY uk_load_shipment_detail (shipment_id, order_detail_id);
