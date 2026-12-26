-- =====================================================================
-- 阶段一 TMS 补全 + 阶段二 Agent / 填报助手 v2 全量幂等数据库迁移
-- 适用：MySQL 5.7+ / 8.0（使用 information_schema + 存储过程判存在，兼容低版本）
-- 用法：mysql -h127.0.0.1 -P3307 -uroot -p ry-vue < stage2_full_migration.sql
-- =====================================================================

USE `ry-vue`;

-- 1. 幂等列添加存储过程
DROP PROCEDURE IF EXISTS `tms_add_col_if_not_exists`;
DELIMITER $$
CREATE PROCEDURE `tms_add_col_if_not_exists`(IN p_table VARCHAR(64), IN p_col VARCHAR(64), IN p_ddl VARCHAR(500))
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = p_table AND COLUMN_NAME = p_col
  ) THEN
    SET @sql = CONCAT('ALTER TABLE `', p_table, '` ADD COLUMN `', p_col, '` ', p_ddl);
    PREPARE stmt FROM @sql;
    EXECUTE stmt;
    DEALLOCATE PREPARE stmt;
  END IF;
END$$
DELIMITER ;

CALL `tms_add_col_if_not_exists`('tms_order', 'raw_address', "VARCHAR(200) DEFAULT NULL COMMENT '原始地址（粘贴原文）' AFTER customer_name");
CALL `tms_add_col_if_not_exists`('tms_order', 'cost_dept', "VARCHAR(64) DEFAULT NULL COMMENT '费用承担部门' AFTER distance_km");
CALL `tms_add_col_if_not_exists`('tms_carrier', 'avatar', "VARCHAR(255) DEFAULT NULL COMMENT '头像地址' AFTER license_file");
DROP PROCEDURE IF EXISTS `tms_add_col_if_not_exists`;

-- 历史订单回填原始地址（省市区已含于详细地址则取详细地址，否则拼接）
UPDATE tms_order
SET raw_address = IF(ship_address LIKE CONCAT(IFNULL(ship_province,''), '%'),
                     ship_address,
                     CONCAT(IFNULL(ship_province,''), IFNULL(ship_city,''), IFNULL(ship_district,''), IFNULL(ship_address,'')))
WHERE del_flag = '0' AND (raw_address IS NULL OR raw_address = '');

-- 2. 助手会话审计表（只记字段名/结论/耗时/token/模型/降级/traceId，绝不存原文与值）
CREATE TABLE IF NOT EXISTS `tms_assistant_audit_session` (
  `audit_id` BIGINT(20) NOT NULL AUTO_INCREMENT COMMENT '审计主键',
  `trace_id` VARCHAR(64) DEFAULT NULL COMMENT '链路追踪ID',
  `session_id` VARCHAR(64) DEFAULT '' COMMENT '会话ID',
  `user_name` VARCHAR(64) DEFAULT '' COMMENT '操作人账号（不落值，仅账号标识用于审计追责）',
  `form_key` VARCHAR(32) DEFAULT '' COMMENT '表单标识',
  `field_names` VARCHAR(1000) DEFAULT '' COMMENT '涉及字段名清单（逗号分隔，不存字段值）',
  `conclusion` VARCHAR(32) DEFAULT '' COMMENT '结论 ok/degraded/error/timeout',
  `latency_ms` INT(11) DEFAULT 0 COMMENT '耗时毫秒',
  `token_count` INT(11) DEFAULT 0 COMMENT '消耗token估算/回传数（无则为0）',
  `model_name` VARCHAR(64) DEFAULT '' COMMENT '模型标识',
  `degraded` CHAR(1) DEFAULT '0' COMMENT '是否降级 0否 1是',
  `schema_version` INT(11) DEFAULT NULL COMMENT 'Schema版本号',
  `create_time` DATETIME DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  PRIMARY KEY (`audit_id`),
  KEY `idx_audit_create_time` (`create_time`),
  KEY `idx_audit_form_time` (`form_key`, `create_time`),
  KEY `idx_audit_trace` (`trace_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='AI助手会话审计（零原文零字段值）';

-- 3. 工具白名单表（form_key × role_key × tool_name）
CREATE TABLE IF NOT EXISTS `tms_assistant_tool_grant` (
  `grant_id` BIGINT(20) NOT NULL AUTO_INCREMENT,
  `form_key` VARCHAR(32) NOT NULL DEFAULT '*' COMMENT '表单标识，* 表示全部',
  `role_key` VARCHAR(64) NOT NULL COMMENT 'RuoYi roleKey 或 MCP 角色',
  `tool_name` VARCHAR(64) NOT NULL COMMENT '工具名（写类工具永不入库放行）',
  `allowed` TINYINT(1) NOT NULL DEFAULT 1 COMMENT '1允许 0显式封禁',
  `del_flag` CHAR(1) NOT NULL DEFAULT '0' COMMENT '0存在 2删除',
  `create_by` VARCHAR(64) DEFAULT '',
  `create_time` DATETIME DEFAULT CURRENT_TIMESTAMP,
  `update_time` DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (`grant_id`),
  UNIQUE KEY `uk_form_role_tool` (`form_key`, `role_key`, `tool_name`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='Agent工具按表单与角色白名单授权';

-- 4. Schema 回滚审计表
CREATE TABLE IF NOT EXISTS `tms_schema_rollback_log` (
  `id` BIGINT(20) NOT NULL AUTO_INCREMENT,
  `form_key` VARCHAR(32) NOT NULL COMMENT '表单标识',
  `from_version` INT(11) DEFAULT NULL COMMENT '回滚前线上版本',
  `to_version` INT(11) DEFAULT NULL COMMENT '回滚恢复到的版本',
  `reason` VARCHAR(500) DEFAULT NULL COMMENT '回滚原因',
  `trigger_type` VARCHAR(16) NOT NULL DEFAULT 'manual' COMMENT 'auto自动/manual手动',
  `error_rate` DECIMAL(6,2) DEFAULT NULL COMMENT '触发时5分钟滚动错误率(%)',
  `sample_count` INT(11) DEFAULT 0 COMMENT '统计窗口内样本数',
  `operator` VARCHAR(64) DEFAULT 'system' COMMENT '操作人（自动回滚为 system:auto-rollback）',
  `create_time` DATETIME DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  KEY `idx_rb_form_time` (`form_key`, `create_time`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='Schema自动/手动回滚审计';

-- 5. 非内置动态表单 JSON 数据表（DynamicForm 零代码落库）
CREATE TABLE IF NOT EXISTS `tms_dynamic_form_record` (
  `record_id` BIGINT(20) NOT NULL AUTO_INCREMENT,
  `form_key` VARCHAR(32) NOT NULL COMMENT '表单标识',
  `schema_version` INT(11) DEFAULT NULL COMMENT '保存时的Schema版本',
  `record_json` LONGTEXT COMMENT '业务字段JSON（已按Schema校验后值）',
  `status` CHAR(1) NOT NULL DEFAULT '0' COMMENT '0正常',
  `del_flag` CHAR(1) NOT NULL DEFAULT '0' COMMENT '0存在 2删除',
  `create_by` VARCHAR(64) DEFAULT NULL,
  `create_time` DATETIME DEFAULT NULL,
  `update_by` VARCHAR(64) DEFAULT NULL,
  `update_time` DATETIME DEFAULT NULL,
  PRIMARY KEY (`record_id`),
  KEY `idx_dfr_form_del` (`form_key`, `del_flag`),
  KEY `idx_dfr_create_time` (`create_time`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='Schema驱动动态表单业务记录';

-- 6. 字典补全
INSERT INTO sys_dict_type (dict_name, dict_type, status, create_by, create_time, remark)
SELECT '计量单位', 'tms_carry_unit', '0', 'admin', NOW(), 'TMS 货物计量单位（吨/千克/桶/件/箱/个/袋）'
FROM DUAL WHERE NOT EXISTS (SELECT 1 FROM sys_dict_type WHERE dict_type = 'tms_carry_unit');

-- 计量单位 7 项
INSERT INTO sys_dict_data (dict_sort, dict_label, dict_value, dict_type, css_class, list_class, is_default, status, create_by, create_time, remark)
SELECT t.sort, t.lbl, t.lbl, 'tms_carry_unit', '', 'default', IF(t.sort=1,'Y','N'), '0', 'admin', NOW(), ''
FROM (SELECT 1 sort, '吨' lbl UNION ALL SELECT 2,'千克' UNION ALL SELECT 3,'桶' UNION ALL SELECT 4,'件'
      UNION ALL SELECT 5,'箱' UNION ALL SELECT 6,'个' UNION ALL SELECT 7,'袋') t
WHERE NOT EXISTS (SELECT 1 FROM sys_dict_data d WHERE d.dict_type='tms_carry_unit' AND d.dict_value=t.lbl);

-- 包装方式补 木箱/纸箱/散装（保留原 吨桶/打托/袋装）
INSERT INTO sys_dict_data (dict_sort, dict_label, dict_value, dict_type, list_class, is_default, status, create_by, create_time)
SELECT t.sort, t.lbl, t.lbl, 'tms_package_type', 'default', 'N', '0', 'admin', NOW()
FROM (SELECT 4 sort, '木箱' lbl UNION ALL SELECT 5,'纸箱' UNION ALL SELECT 6,'散装') t
WHERE NOT EXISTS (SELECT 1 FROM sys_dict_data d WHERE d.dict_type='tms_package_type' AND d.dict_value=t.lbl);

-- 运单状态补 10 待接单（M-05 兼容 Tab）
INSERT INTO sys_dict_data (dict_sort, dict_label, dict_value, dict_type, list_class, is_default, status, create_by, create_time)
SELECT 0, '待接单', '10', 'tms_shipment_status', 'info', 'N', '0', 'admin', NOW()
FROM DUAL WHERE NOT EXISTS (SELECT 1 FROM sys_dict_data WHERE dict_type='tms_shipment_status' AND dict_value='10');

-- 调度状态字典 tms_dispatch_status 确保存在（Web 查询/列表字典）
INSERT INTO sys_dict_type (dict_name, dict_type, status, create_by, create_time, remark)
SELECT '订单调度状态', 'tms_dispatch_status', '0', 'admin', NOW(), '0待调度 1部分调度 2完全调度'
FROM DUAL WHERE NOT EXISTS (SELECT 1 FROM sys_dict_type WHERE dict_type = 'tms_dispatch_status');
INSERT INTO sys_dict_data (dict_sort, dict_label, dict_value, dict_type, list_class, is_default, status, create_by, create_time)
SELECT t.sort, t.lbl, t.val, 'tms_dispatch_status', t.cls, IF(t.val='0','Y','N'), '0', 'admin', NOW()
FROM (SELECT 1 sort, '待调度' lbl, '0' val, 'info' cls UNION ALL SELECT 2,'部分调度','1','warning' UNION ALL SELECT 3,'完全调度','2','success') t
WHERE NOT EXISTS (SELECT 1 FROM sys_dict_data d WHERE d.dict_type='tms_dispatch_status' AND d.dict_value=t.val);

-- 7. 菜单与按钮权限
-- 智能调度工作台 C 菜单（2091 保留 F 按钮权限点 tms:agent:use）
INSERT INTO sys_menu (menu_id, menu_name, parent_id, order_num, path, component, is_frame, is_cache, menu_type, visible, status, perms, icon, create_by, create_time, remark)
SELECT 2092, '智能调度工作台', 2000, 91, 'agent-workbench', 'tms/agent/index', 1, 0, 'C', '0', '0', 'tms:agent:use', 'el-icon-magic-stick', 'admin', NOW(), '阶段二 Agent 工具调用工作台'
FROM DUAL WHERE NOT EXISTS (SELECT 1 FROM sys_menu WHERE menu_id = 2092);

-- 动态表单通用运行页 C 菜单（DynamicForm 零代码运行）
INSERT INTO sys_menu (menu_id, menu_name, parent_id, order_num, path, component, is_frame, is_cache, menu_type, visible, status, perms, icon, create_by, create_time, remark)
SELECT 2093, '动态表单', 2000, 92, 'dynamic-form', 'tms/formschema/runtime', 1, 0, 'C', '0', '0', 'tms:schema:list', 'el-icon-tickets', 'admin', NOW(), '非内置表单零前端代码运行页（支持 ?formKey=xxx）'
FROM DUAL WHERE NOT EXISTS (SELECT 1 FROM sys_menu WHERE menu_id = 2093);

-- 动态表单数据按钮权限
INSERT INTO sys_menu (menu_id, menu_name, parent_id, order_num, path, component, is_frame, is_cache, menu_type, visible, status, perms, icon, create_by, create_time)
SELECT m.menu_id, m.name, 2093, m.ord, '', '', 1, 0, 'F', '0', '0', m.perms, '#', 'admin', NOW()
FROM (SELECT 2094 menu_id, '动态数据查询' name, 1 ord, 'tms:dynamic:query' perms
      UNION ALL SELECT 2095,'动态数据新增',2,'tms:dynamic:add'
      UNION ALL SELECT 2096,'动态数据修改',3,'tms:dynamic:edit'
      UNION ALL SELECT 2097,'动态数据删除',4,'tms:dynamic:remove') m
WHERE NOT EXISTS (SELECT 1 FROM sys_menu s WHERE s.menu_id = m.menu_id);

-- Schema 回滚审计查询按钮权限
INSERT INTO sys_menu (menu_id, menu_name, parent_id, order_num, path, component, is_frame, is_cache, menu_type, visible, status, perms, icon, create_by, create_time)
SELECT 2086, 'Schema回滚记录', 2080, 7, '', '', 1, 0, 'F', '0', '0', 'tms:schema:rollback', '#', 'admin', NOW()
FROM DUAL WHERE NOT EXISTS (SELECT 1 FROM sys_menu WHERE menu_id = 2086);

-- 7.1 角色 100（tmsDispatcher 调度员）授权：业务模块查询/新增/修改/导出、运单与磅单审核、填报助手、Schema查询、观测、工作台、动态表单
INSERT INTO sys_role_menu (role_id, menu_id)
SELECT 100, m.menu_id FROM sys_menu m
WHERE m.menu_id IN (
  2000,
  2010,2011,2012,2013,2015,
  2020,2021,2022,2023,2025,
  2030,2031,2032,2033,2035,
  2040,2041,2042,2043,2045,
  2050,2051,2052,2053,2055,2057,2058,
  2060,2061,2062,2063,
  2070,
  2080,2081,2082,2083,2085,2086,
  2090,2091,2092,2093,2094,2095,2096,2097
)
AND NOT EXISTS (SELECT 1 FROM sys_role_menu rm WHERE rm.role_id = 100 AND rm.menu_id = m.menu_id);

-- 8. 发布 order Schema v2（幂等：若当前 online 的 yaml_content 尚不含 rawAddress 才插入新版本）
UPDATE tms_form_schema SET status = 'offline', update_by = 'migration', update_time = NOW()
WHERE form_key = 'order' AND status = 'online' AND yaml_content NOT LIKE '%rawAddress%';

-- order v2 与 warehouse 在线版本由 tools/apply_full_migration.py 参数化事务写入
-- 真实 v2 YAML 由 tools/apply_full_migration.py 从 assistant-service/schemas_data/order.yaml 参数化事务写入，避免 SQL 转义问题。
