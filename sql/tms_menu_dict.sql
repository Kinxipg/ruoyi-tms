-- ----------------------------------------------------------------------------
-- 若依 TMS 阶段一：字典 + 菜单 + 角色演示数据
-- 执行：mysql --host=127.0.0.1 -P3307 -uroot -p123456 ry-vue < sql/tms_menu_dict.sql
-- 说明：本脚本可重复执行（先删后插），只影响 tms_* 字典与 2000~2099 菜单
-- ----------------------------------------------------------------------------

SET NAMES utf8mb4;

-- ============================================================================
-- 一、数据字典
-- ============================================================================
DELETE FROM sys_dict_data WHERE dict_type LIKE 'tms\_%';
DELETE FROM sys_dict_type WHERE dict_type LIKE 'tms\_%';

INSERT INTO sys_dict_type (dict_id, dict_name, dict_type, status, create_by, create_time, remark) VALUES
(500, 'TMS包装类型',   'tms_package_type',        '0', 'admin', sysdate(), '吨桶/打托/袋装'),
(501, 'TMS准驾车型',   'tms_license_type',        '0', 'admin', sysdate(), 'A1/A2/B2/C1'),
(502, 'TMS运输类型',   'tms_transport_type',      '0', 'admin', sysdate(), '整车/零担/拼车'),
(503, 'TMS订单调度状态','tms_order_dispatch_status','0','admin', sysdate(), '0待调度 1部分调度 2完全调度'),
(504, 'TMS运单状态',   'tms_shipment_status',     '0', 'admin', sysdate(), '20待提货 30运输中 40已签收'),
(505, 'TMS磅单审核状态','tms_audit_status',       '0', 'admin', sysdate(), '0待审核 1通过 2驳回'),
(506, 'TMS号牌类型',   'tms_plate_type',          '0', 'admin', sysdate(), '蓝牌/黄牌/新能源/挂车'),
(507, 'TMS通用状态',   'tms_common_status',       '0', 'admin', sysdate(), '承运商/司机/车辆状态'),
(508, 'TMS订单来源',   'tms_order_source',        '0', 'admin', sysdate(), '手工录入/API对接/ERP导入');

INSERT INTO sys_dict_data (dict_code, dict_sort, dict_label, dict_value, dict_type, css_class, list_class, is_default, status, create_by, create_time, remark) VALUES
-- 包装类型
(5000, 1, '吨桶', '吨桶', 'tms_package_type', '', 'primary', 'Y', '0', 'admin', sysdate(), ''),
(5001, 2, '打托', '打托', 'tms_package_type', '', 'success', 'N', '0', 'admin', sysdate(), ''),
(5002, 3, '袋装', '袋装', 'tms_package_type', '', 'warning', 'N', '0', 'admin', sysdate(), ''),
-- 准驾车型
(5010, 1, 'A1', 'A1', 'tms_license_type', '', 'danger',  'N', '0', 'admin', sysdate(), '大型客车'),
(5011, 2, 'A2', 'A2', 'tms_license_type', '', 'warning', 'Y', '0', 'admin', sysdate(), '牵引车'),
(5012, 3, 'B2', 'B2', 'tms_license_type', '', 'primary', 'N', '0', 'admin', sysdate(), '大型货车'),
(5013, 4, 'C1', 'C1', 'tms_license_type', '', 'info',    'N', '0', 'admin', sysdate(), '小型汽车'),
-- 运输类型
(5020, 1, '整车', '整车', 'tms_transport_type', '', 'primary', 'Y', '0', 'admin', sysdate(), ''),
(5021, 2, '零担', '零担', 'tms_transport_type', '', 'success', 'N', '0', 'admin', sysdate(), ''),
(5022, 3, '拼车', '拼车', 'tms_transport_type', '', 'warning', 'N', '0', 'admin', sysdate(), ''),
-- 订单调度状态
(5030, 1, '待调度',   '0', 'tms_order_dispatch_status', '', 'info',    'Y', '0', 'admin', sysdate(), ''),
(5031, 2, '部分调度', '1', 'tms_order_dispatch_status', '', 'warning', 'N', '0', 'admin', sysdate(), ''),
(5032, 3, '完全调度', '2', 'tms_order_dispatch_status', '', 'success', 'N', '0', 'admin', sysdate(), ''),
-- 运单状态
(5040, 1, '待提货', '20', 'tms_shipment_status', '', 'warning', 'Y', '0', 'admin', sysdate(), ''),
(5041, 2, '运输中', '30', 'tms_shipment_status', '', 'primary', 'N', '0', 'admin', sysdate(), ''),
(5042, 3, '已签收', '40', 'tms_shipment_status', '', 'success', 'N', '0', 'admin', sysdate(), ''),
-- 磅单审核状态
(5050, 1, '待审核',   '0', 'tms_audit_status', '', 'warning', 'Y', '0', 'admin', sysdate(), ''),
(5051, 2, '审核通过', '1', 'tms_audit_status', '', 'success', 'N', '0', 'admin', sysdate(), ''),
(5052, 3, '审核驳回', '2', 'tms_audit_status', '', 'danger',  'N', '0', 'admin', sysdate(), ''),
-- 号牌类型
(5060, 1, '蓝牌',   '蓝牌',   'tms_plate_type', '', 'primary', 'Y', '0', 'admin', sysdate(), ''),
(5061, 2, '黄牌',   '黄牌',   'tms_plate_type', '', 'warning', 'N', '0', 'admin', sysdate(), ''),
(5062, 3, '新能源', '新能源', 'tms_plate_type', '', 'success', 'N', '0', 'admin', sysdate(), ''),
(5063, 4, '挂车',   '挂车',   'tms_plate_type', '', 'info',    'N', '0', 'admin', sysdate(), ''),
-- 通用状态
(5070, 1, '正常', '0', 'tms_common_status', '', 'primary', 'Y', '0', 'admin', sysdate(), ''),
(5071, 2, '停用', '1', 'tms_common_status', '', 'danger',  'N', '0', 'admin', sysdate(), ''),
-- 订单来源
(5080, 1, '手工录入', '0', 'tms_order_source', '', 'primary', 'Y', '0', 'admin', sysdate(), ''),
(5081, 2, 'API对接',  '1', 'tms_order_source', '', 'success', 'N', '0', 'admin', sysdate(), ''),
(5082, 3, 'ERP导入',  '2', 'tms_order_source', '', 'info',    'N', '0', 'admin', sysdate(), '');

-- ============================================================================
-- 二、菜单（2000~2099 段落，可重复执行）
-- ============================================================================
DELETE FROM sys_role_menu WHERE menu_id BETWEEN 2000 AND 2099;
DELETE FROM sys_menu WHERE menu_id BETWEEN 2000 AND 2099;

-- 一级目录
INSERT INTO sys_menu (menu_id, menu_name, parent_id, order_num, path, component, query, is_frame, is_cache, menu_type, visible, status, perms, icon, create_by, create_time, remark) VALUES
(2000, 'TMS运输管理', 0, 4, 'tms', NULL, '', 1, 0, 'M', '0', '0', '', 'international', 'admin', sysdate(), 'TMS 目录');

-- 承运商
INSERT INTO sys_menu (menu_id, menu_name, parent_id, order_num, path, component, query, is_frame, is_cache, menu_type, visible, status, perms, icon, create_by, create_time, remark) VALUES
(2010, '承运商管理', 2000, 1, 'carrier', 'tms/carrier/index', '', 1, 0, 'C', '0', '0', 'tms:carrier:list',   'peoples', 'admin', sysdate(), ''),
(2011, '承运商查询', 2010, 1, '', '', '', 1, 0, 'F', '0', '0', 'tms:carrier:query',   '#', 'admin', sysdate(), ''),
(2012, '承运商新增', 2010, 2, '', '', '', 1, 0, 'F', '0', '0', 'tms:carrier:add',     '#', 'admin', sysdate(), ''),
(2013, '承运商修改', 2010, 3, '', '', '', 1, 0, 'F', '0', '0', 'tms:carrier:edit',    '#', 'admin', sysdate(), ''),
(2014, '承运商删除', 2010, 4, '', '', '', 1, 0, 'F', '0', '0', 'tms:carrier:remove',  '#', 'admin', sysdate(), ''),
(2015, '承运商导出', 2010, 5, '', '', '', 1, 0, 'F', '0', '0', 'tms:carrier:export',  '#', 'admin', sysdate(), '');

-- 司机
INSERT INTO sys_menu (menu_id, menu_name, parent_id, order_num, path, component, query, is_frame, is_cache, menu_type, visible, status, perms, icon, create_by, create_time, remark) VALUES
(2020, '司机管理', 2000, 2, 'driver', 'tms/driver/index', '', 1, 0, 'C', '0', '0', 'tms:driver:list',   'user', 'admin', sysdate(), ''),
(2021, '司机查询', 2020, 1, '', '', '', 1, 0, 'F', '0', '0', 'tms:driver:query',   '#', 'admin', sysdate(), ''),
(2022, '司机新增', 2020, 2, '', '', '', 1, 0, 'F', '0', '0', 'tms:driver:add',     '#', 'admin', sysdate(), ''),
(2023, '司机修改', 2020, 3, '', '', '', 1, 0, 'F', '0', '0', 'tms:driver:edit',    '#', 'admin', sysdate(), ''),
(2024, '司机删除', 2020, 4, '', '', '', 1, 0, 'F', '0', '0', 'tms:driver:remove',  '#', 'admin', sysdate(), ''),
(2025, '司机导出', 2020, 5, '', '', '', 1, 0, 'F', '0', '0', 'tms:driver:export',  '#', 'admin', sysdate(), '');

-- 车辆
INSERT INTO sys_menu (menu_id, menu_name, parent_id, order_num, path, component, query, is_frame, is_cache, menu_type, visible, status, perms, icon, create_by, create_time, remark) VALUES
(2030, '车辆管理', 2000, 3, 'vehicle', 'tms/vehicle/index', '', 1, 0, 'C', '0', '0', 'tms:vehicle:list',   'guide', 'admin', sysdate(), ''),
(2031, '车辆查询', 2030, 1, '', '', '', 1, 0, 'F', '0', '0', 'tms:vehicle:query',   '#', 'admin', sysdate(), ''),
(2032, '车辆新增', 2030, 2, '', '', '', 1, 0, 'F', '0', '0', 'tms:vehicle:add',     '#', 'admin', sysdate(), ''),
(2033, '车辆修改', 2030, 3, '', '', '', 1, 0, 'F', '0', '0', 'tms:vehicle:edit',    '#', 'admin', sysdate(), ''),
(2034, '车辆删除', 2030, 4, '', '', '', 1, 0, 'F', '0', '0', 'tms:vehicle:remove',  '#', 'admin', sysdate(), ''),
(2035, '车辆导出', 2030, 5, '', '', '', 1, 0, 'F', '0', '0', 'tms:vehicle:export',  '#', 'admin', sysdate(), '');

-- 订单
INSERT INTO sys_menu (menu_id, menu_name, parent_id, order_num, path, component, query, is_frame, is_cache, menu_type, visible, status, perms, icon, create_by, create_time, remark) VALUES
(2040, '订单管理', 2000, 4, 'order', 'tms/order/index', '', 1, 0, 'C', '0', '0', 'tms:order:list',   'form', 'admin', sysdate(), ''),
(2041, '订单查询', 2040, 1, '', '', '', 1, 0, 'F', '0', '0', 'tms:order:query',   '#', 'admin', sysdate(), ''),
(2042, '订单新增', 2040, 2, '', '', '', 1, 0, 'F', '0', '0', 'tms:order:add',     '#', 'admin', sysdate(), ''),
(2043, '订单修改', 2040, 3, '', '', '', 1, 0, 'F', '0', '0', 'tms:order:edit',    '#', 'admin', sysdate(), ''),
(2044, '订单删除', 2040, 4, '', '', '', 1, 0, 'F', '0', '0', 'tms:order:remove',  '#', 'admin', sysdate(), ''),
(2045, '订单导出', 2040, 5, '', '', '', 1, 0, 'F', '0', '0', 'tms:order:export',  '#', 'admin', sysdate(), '');

-- 运单
INSERT INTO sys_menu (menu_id, menu_name, parent_id, order_num, path, component, query, is_frame, is_cache, menu_type, visible, status, perms, icon, create_by, create_time, remark) VALUES
(2050, '运单管理', 2000, 5, 'shipment', 'tms/shipment/index', '', 1, 0, 'C', '0', '0', 'tms:shipment:list',   'shopping', 'admin', sysdate(), ''),
(2051, '运单查询', 2050, 1, '', '', '', 1, 0, 'F', '0', '0', 'tms:shipment:query',   '#', 'admin', sysdate(), ''),
(2052, '运单新增', 2050, 2, '', '', '', 1, 0, 'F', '0', '0', 'tms:shipment:add',     '#', 'admin', sysdate(), ''),
(2053, '运单修改', 2050, 3, '', '', '', 1, 0, 'F', '0', '0', 'tms:shipment:edit',    '#', 'admin', sysdate(), ''),
(2054, '运单删除', 2050, 4, '', '', '', 1, 0, 'F', '0', '0', 'tms:shipment:remove',  '#', 'admin', sysdate(), ''),
(2055, '运单导出', 2050, 5, '', '', '', 1, 0, 'F', '0', '0', 'tms:shipment:export',  '#', 'admin', sysdate(), ''),
(2057, '运单建单页', 2000, 6, 'shipment-create', 'tms/shipment/create', '', 1, 0, 'C', '1', '0', 'tms:shipment:add',   '#', 'admin', sysdate(), '隐藏路由：从订单创建运单'),
(2058, '运单详情页', 2000, 7, 'shipment-detail', 'tms/shipment/detail', '', 1, 0, 'C', '1', '0', 'tms:shipment:query', '#', 'admin', sysdate(), '隐藏路由：运单详情（?shipmentId=）');

-- 磅单审核
INSERT INTO sys_menu (menu_id, menu_name, parent_id, order_num, path, component, query, is_frame, is_cache, menu_type, visible, status, perms, icon, create_by, create_time, remark) VALUES
(2060, '磅单审核', 2000, 8, 'pod', 'tms/pod/index', '', 1, 0, 'C', '0', '0', 'tms:pod:list',  'checkbox', 'admin', sysdate(), ''),
(2061, '磅单查询', 2060, 1, '', '', '', 1, 0, 'F', '0', '0', 'tms:pod:query',  '#', 'admin', sysdate(), ''),
(2062, '磅单审核', 2060, 2, '', '', '', 1, 0, 'F', '0', '0', 'tms:pod:audit',  '#', 'admin', sysdate(), ''),
(2063, '磅单导出', 2060, 3, '', '', '', 1, 0, 'F', '0', '0', 'tms:pod:export', '#', 'admin', sysdate(), 'P-10 修复：导出按钮与接口权限串对齐');

-- 阶段二：智能填报助手权限点（F 型按钮，用于前端悬浮入口的权限控制）
INSERT INTO sys_menu (menu_id, menu_name, parent_id, order_num, path, component, query, is_frame, is_cache, menu_type, visible, status, perms, icon, create_by, create_time, remark) VALUES
(2070, '智能填报', 2000, 9, '', '', '', 1, 0, 'F', '0', '0', 'tms:assistant:fill', '#', 'admin', sysdate(), '阶段二 AI 填报助手入口权限'),
(2091, '智能调度工作台', 2000, 12, '', '', '', 1, 0, 'F', '0', '0', 'tms:agent:use', '#', 'admin', sysdate(), 'Agent 工作台入口权限（无此权限不显示入口，接口也会拒绝）');

-- 阶段二 v2 P0：表单 Schema 版本管理（零代码接入新表单的入口：新增 YAML 版本 → 发布/灰度 → 侧车自动生效）
INSERT INTO sys_menu (menu_id, menu_name, parent_id, order_num, path, component, query, is_frame, is_cache, menu_type, visible, status, perms, icon, create_by, create_time, remark) VALUES
(2080, '表单Schema', 2000, 10, 'form-schema', 'tms/formschema/index', '', 1, 0, 'C', '0', '0', 'tms:schema:list',    'edit', 'admin', sysdate(), '阶段二 v2：表单 Schema 版本管理（新增表单不改代码）'),
(2090, '助手观测', 2000, 11, 'assistant-metrics', 'tms/assistant/metrics', '', 1, 0, 'C', '0', '0', 'tms:assistant:fill', 'chart', 'admin', sysdate(), '阶段二 M4：填报助手调用量/耗时/token/降级率看板'),
(2081, 'Schema查询', 2080, 1, '', '', '', 1, 0, 'F', '0', '0', 'tms:schema:query',   '#', 'admin', sysdate(), ''),
(2082, 'Schema新增', 2080, 2, '', '', '', 1, 0, 'F', '0', '0', 'tms:schema:add',     '#', 'admin', sysdate(), '新增草稿版本'),
(2083, 'Schema修改', 2080, 3, '', '', '', 1, 0, 'F', '0', '0', 'tms:schema:edit',    '#', 'admin', sysdate(), '仅草稿可改'),
(2084, 'Schema删除', 2080, 4, '', '', '', 1, 0, 'F', '0', '0', 'tms:schema:remove',  '#', 'admin', sysdate(), '线上/灰度需先下线'),
(2085, 'Schema发布', 2080, 5, '', '', '', 1, 0, 'F', '0', '0', 'tms:schema:publish', '#', 'admin', sysdate(), '发布/灰度/下线');

-- ============================================================================
-- 三、演示角色（验证"新建角色权限立即生效"：只有订单/运单查看，无增删改）
-- ============================================================================
DELETE FROM sys_user_role WHERE user_id = 100;
DELETE FROM sys_role_menu  WHERE role_id = 100;
DELETE FROM sys_user WHERE user_id = 100;
DELETE FROM sys_role WHERE role_id = 100;

INSERT INTO sys_role (role_id, role_name, role_key, role_sort, data_scope, menu_check_strictly, dept_check_strictly, status, del_flag, create_by, create_time, remark) VALUES
(100, 'TMS调度员', 'tmsDispatcher', 10, '5', 1, 1, '0', '0', 'admin', sysdate(), '仅订单/运单查询权限，仅本人数据，用于验证权限控制');

INSERT INTO sys_role_menu (role_id, menu_id) VALUES
(100, 2000), (100, 2040), (100, 2041), (100, 2050), (100, 2051), (100, 2058), (100, 2091);

-- 演示账号 tms01 / 111111（与承运商端演示密码一致）
INSERT INTO sys_user (user_id, dept_id, user_name, nick_name, user_type, email, phonenumber, sex, avatar, password, status, del_flag, login_ip, login_date, create_by, create_time, remark) VALUES
(100, 103, 'tms01', 'TMS调度员', '00', 'tms01@example.com', '13800000009', '0', '', '$2a$10$ydv4Pq4YiPWy1gm7IMKx0eTPjJbTfkqKfQYRqD2V400PpGylGCcYi', '0', '0', '', NULL, 'admin', sysdate(), '演示账号：仅订单/运单查询');

INSERT INTO sys_user_role (user_id, role_id) VALUES (100, 100);
