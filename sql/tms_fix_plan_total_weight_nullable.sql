-- 修复：plan_total_weight 原 NOT NULL DEFAULT 0.000 导致未填计划总重落库为 0，
-- 提货改 plan_ship_qty 时 0 不等于旧 plan_ship_qty 也不同步，回单复磅按 0 吨误判强制要复磅。
-- 统一改为允许 NULL；存量 0 且 plan_ship_qty > 0 的脏值清空为 NULL（代码层对 >0 才作对比基准，双保险）。
ALTER TABLE tms_shipment
  MODIFY COLUMN plan_total_weight decimal(14,3) DEFAULT NULL COMMENT '计划总重量(为空或0时按计划发货量plan_ship_qty兜底)';

UPDATE tms_shipment
   SET plan_total_weight = NULL
 WHERE plan_total_weight = 0 AND plan_ship_qty > 0;
