-- ----------------------------------------------------------------------------
-- 若依 TMS 阶段一：演示数据
-- 执行：mysql --host=127.0.0.1 -P3307 -uroot -p123456 ry-vue < sql/tms_demo_data.sql
-- 账号：carrier01 / 111111      carrier02 / 111111   （BCrypt，与 tms01 同源哈希）
-- 内容：2 承运商、4 司机、4 车辆、5 订单（9 条明细）、3 张运单、2 条回单
--   运单 100 已签收(status=40，回单已审核通过，签收 17.82 吨)
--   运单 101 运输中(status=30，回单待审核)
--   运单 102 待提货(status=20，尚未录入派车信息)
--   订单 100/101/102 之外的 103/104 为“无运单”订单，用于现场演示新建配载
-- ----------------------------------------------------------------------------

SET NAMES utf8mb4;

DELETE FROM tms_shipment_load;
DELETE FROM tms_pod_record;
DELETE FROM tms_shipment;
DELETE FROM tms_order_detail;
DELETE FROM tms_order;
DELETE FROM tms_driver;
DELETE FROM tms_vehicle;
DELETE FROM tms_carrier;

ALTER TABLE tms_carrier AUTO_INCREMENT = 100;
ALTER TABLE tms_driver AUTO_INCREMENT = 100;
ALTER TABLE tms_vehicle AUTO_INCREMENT = 100;
ALTER TABLE tms_order AUTO_INCREMENT = 100;
ALTER TABLE tms_order_detail AUTO_INCREMENT = 100;

-- ----------------------------
-- 承运商
-- ----------------------------
INSERT INTO tms_carrier (carrier_id, carrier_name, carrier_code, contact_person, contact_phone, email, address, license_no, license_file, contract_start, contract_end, settle_type, tax_rate, invoice_type, login_name, password, status, del_flag, create_by, create_time, remark) VALUES
(100, '宁波顺达物流有限公司', 'TMS-C001', '王长顺', '13800001111', 'wcs@shunda-logistics.com', '浙江省宁波市北仑区港务大道 88 号',
 '浙交运管许可甬字第 330201000001 号', '', '2024-01-01', '2027-12-31', '月结', 9.00, '增值税专用发票', 'carrier01',
 '$2a$10$ydv4Pq4YiPWy1gm7IMKx0eTPjJbTfkqKfQYRqD2V400PpGylGCcYi', '0', '0', 'admin', sysdate(), '演示承运商一'),
(101, '上海捷运运输有限公司', 'TMS-C002', '陈捷', '13800002222', 'chenjie@jieyun-trans.com', '上海市宝山区蕴川路 1588 号',
 '沪交运管许可宝字第 310113000002 号', '', '2023-06-01', '2026-12-31', '现结', 6.00, '增值税普通发票', 'carrier02',
 '$2a$10$ydv4Pq4YiPWy1gm7IMKx0eTPjJbTfkqKfQYRqD2V400PpGylGCcYi', '0', '0', 'admin', sysdate(), '演示承运商二');

-- ----------------------------
-- 车辆
-- ----------------------------
INSERT INTO tms_vehicle (vehicle_id, carrier_id, plate_no, plate_type, vehicle_type, length_m, load_ton, owner_name, road_transport_no, insurance_expire, status, del_flag, create_by, create_time, remark) VALUES
(100, 100, '浙B12345', '黄牌', '重型半挂牵引车', 17.50, 30.00, '宁波顺达物流有限公司', '浙交运管甬字 3302010001', '2027-03-15', '0', '0', 'admin', sysdate(), ''),
(101, 100, '浙B67890', '黄牌', '重型厢式货车',   9.60, 18.00, '宁波顺达物流有限公司', '浙交运管甬字 3302010002', '2026-12-20', '0', '0', 'admin', sysdate(), ''),
(102, 101, '沪A12345', '新能源', '轻型厢式货车',  4.20,  4.50, '上海捷运运输有限公司', '沪交运管宝字 3101130001', '2027-01-10', '0', '0', 'admin', sysdate(), ''),
(103, 101, '沪A67890', '黄牌', '重型自卸货车',   10.00, 25.00, '上海捷运运输有限公司', '沪交运管宝字 3101130002', '2026-12-05', '0', '0', 'admin', sysdate(), '');

-- ----------------------------
-- 司机
-- ----------------------------
INSERT INTO tms_driver (driver_id, carrier_id, driver_name, phone, id_card, id_card_img, license_no, license_img, license_type, license_expire, default_vehicle_id, status, del_flag, create_by, create_time, remark) VALUES
(100, 100, '张伟', '13900001111', '330203198805124514', '', '330203198805124514', '', 'A2', '2028-05-12', 100, '0', '0', 'admin', sysdate(), ''),
(101, 100, '李强', '13900002222', '330206199003076630', '', '330206199003076630', '', 'B2', '2027-03-07', 101, '0', '0', 'admin', sysdate(), ''),
(102, 101, '王磊', '13900003333', '310113199207158819', '', '310113199207158819', '', 'A2', '2029-07-15', 102, '0', '0', 'admin', sysdate(), ''),
(103, 101, '刘洋', '13900004444', '310115198506209952', '', '310115198506209952', '', 'C1', '2027-06-20', 103, '0', '0', 'admin', sysdate(), '');

-- ----------------------------
-- 订单 + 明细
-- ----------------------------
INSERT INTO tms_order (order_id, order_no, source_type, customer_name, ship_province, ship_city, ship_district, ship_address, recv_province, recv_city, recv_district, recv_address, contact_person, contact_phone, distance_km, dispatch_status, del_flag, create_by, create_time, remark) VALUES
(100, 'TMS20261130001', '0', '宁波蓝天化工有限公司', '浙江省', '宁波市', '北仑区', '霞浦街道临港工业区化工路 18 号',
 '江苏省', '苏州市', '吴中区', '木渎镇金枫路 216 号 3 号仓库', '赵敏', '13700001111', 320.50, '0', '0', 'admin', sysdate(), '演示订单一'),
(101, 'TMS20261130002', '0', '恒力新材料（南京）有限公司', '江苏省', '南京市', '栖霞区', '尧化门街道恒达路 9 号',
 '上海市', '上海市', '浦东新区', '外高桥保税区富特北路 211 号', '孙浩', '13700002222', 285.00, '0', '0', 'admin', sysdate(), '演示订单二'),
(102, 'TMS20261130003', '0', '万华化学（烟台）有限公司', '山东省', '烟台市', '芝罘区', '幸福南路 12 号万华工业园',
 '浙江省', '杭州市', '余杭区', '良渚街道通运路 66 号物流中心', '周婷', '13700003333', 905.20, '0', '0', 'admin', sysdate(), '演示订单三');

INSERT INTO tms_order_detail (detail_id, order_id, material_code, goods_name, package_type, plan_qty, dispatched_qty, unit, create_by, create_time, remark) VALUES
(100, 100, 'M-NAOH-32', '32% 液碱', '吨桶', 20.000, 0.000, '吨', 'admin', sysdate(), ''),
(101, 100, 'M-PVC-SG5', 'PVC 树脂 SG-5', '袋装', 30.000, 0.000, '吨', 'admin', sysdate(), ''),
(102, 101, 'M-RESIN-01', '环氧树脂 E-51', '打托', 100.000, 0.000, '桶', 'admin', sysdate(), ''),
(103, 101, 'M-ADD-07', '固化剂 T-31', '吨桶', 5.000, 0.000, '吨', 'admin', sysdate(), ''),
(104, 102, 'M-MDI-01', '聚合 MDI', '吨桶', 12.000, 0.000, '吨', 'admin', sysdate(), ''),
(105, 102, 'M-PPG-02', '聚醚多元醇', '打托', 40.000, 0.000, '桶', 'admin', sysdate(), ''),
(106, 102, 'M-BARREL-03', '包装钢桶', '袋装', 60.000, 0.000, '个', 'admin', sysdate(), '');

-- ----------------------------
-- 演示用完整作业链路：1 张已签收运单（含审核通过磅单） + 1 张运输中运单（含待审核磅单）
-- ----------------------------
INSERT INTO tms_order (order_id, order_no, source_type, customer_name, ship_province, ship_city, ship_district, ship_address, recv_province, recv_city, recv_district, recv_address, contact_person, contact_phone, distance_km, dispatch_status, del_flag, create_by, create_time, remark) VALUES
(103, 'TMS20261130004', '0', '台化兴业（宁波）有限公司', '浙江省', '宁波市', '北仑区', '大榭开发区环岛西路 66 号',
 '广东省', '广州市', '黄埔区', '云埔工业区开创大道 1188 号', '陈立', '13700004444', 1360.80, '2', '0', 'admin', sysdate(), '演示订单四（已全部调度）'),
(104, 'TMS20261130005', '0', '浙江龙盛集团股份有限公司', '浙江省', '绍兴市', '上虞区', '杭州湾上虞经济技术开发区纬七路 8 号',
 '江苏省', '无锡市', '惠山区', '堰桥街道惠山大道 1088 号', '胡明', '13700005555', 210.40, '2', '0', 'admin', sysdate(), '演示订单五（已全部调度）');

INSERT INTO tms_order_detail (detail_id, order_id, material_code, goods_name, package_type, plan_qty, dispatched_qty, unit, create_by, create_time, remark) VALUES
(107, 103, 'M-STYRENE-01', '苯乙烯', '吨桶', 18.000, 18.000, '吨', 'admin', sysdate(), ''),
(108, 104, 'M-DYE-09', '分散染料 E-RD', '袋装', 25.000, 25.000, '吨', 'admin', sysdate(), '');

INSERT INTO tms_shipment (shipment_id, shipment_no, carrier_id, transport_type, plan_ship_qty, plan_total_weight, driver_id, driver_name, driver_phone, driver_id_card, driver_license_no, vehicle_id, plate_no, vehicle_type, ship_time, sign_qty, sign_time, status, company_pod_no, del_flag, create_by, create_time, remark) VALUES
(100, 'YS202611300001', 100, '整车', 18.000, 18.000, 100, '张伟', '13900001111', '330203198805124514', '330203198805124514', 100, '浙B12345', '重型半挂牵引车',
 '2026-11-29 08:20:00', 17.820, '2026-11-30 09:45:00', '40', 'GS-20261130-1001', '0', 'admin', sysdate(), '演示运单（已签收）'),
(101, 'YS202611300002', 100, '整车', 25.000, 25.000, 101, '李强', '13900002222', '330206199003076630', '330206199003076630', 101, '浙B67890', '重型厢式货车',
 '2026-11-30 07:40:00', NULL, NULL, '30', 'GS-20261130-1002', '0', 'admin', sysdate(), '演示运单（运输中，待审核回单）');

INSERT INTO tms_shipment_load (load_id, shipment_id, order_id, order_detail_id, order_no, goods_name, package_type, load_qty, unit, create_time) VALUES
(100, 100, 103, 107, 'TMS20261130004', '苯乙烯', '吨桶', 18.000, '吨', sysdate()),
(101, 101, 104, 108, 'TMS20261130005', '分散染料 E-RD', '袋装', 25.000, '吨', sysdate());

INSERT INTO tms_pod_record (pod_id, shipment_id, shipment_no, sign_photo, reweight_photo, sign_qty, company_pod_no, submit_time, audit_status, audit_remark, audit_by, audit_time, del_flag, create_by, create_time, remark) VALUES
(100, 100, 'YS202611300001', '/profile/upload/2026/11/30/sign-demo.png', '/profile/upload/2026/11/30/reweight-demo.png', 17.820, 'GS-20261130-1001',
 '2026-11-30 09:50:00', '1', '磅单核对无误，数量与客户签收一致', 'admin', '2026-11-30 10:15:00', '0', 'carrier01', sysdate(), ''),
(101, 101, 'YS202611300002', '/profile/upload/2026/11/30/sign-demo.png', '/profile/upload/2026/11/30/reweight-demo.png', 24.500, 'GS-20261130-1002',
 '2026-11-30 16:05:00', '0', '', '', NULL, '0', 'carrier01', sysdate(), '');

-- ----------------------------
-- 移动端现场演示用：1 张待提货运单（尚未录入派车信息）
-- 说明：订单 102 仅有 1 条明细已配载 12 吨，订单调度状态为部分调度
-- ----------------------------
UPDATE tms_order_detail SET dispatched_qty = 12.000 WHERE detail_id = 104;
UPDATE tms_order SET dispatch_status = '1' WHERE order_id = 102;

INSERT INTO tms_shipment (shipment_id, shipment_no, carrier_id, transport_type, plan_ship_qty, plan_total_weight, driver_id, driver_name, vehicle_id, plate_no, status, del_flag, create_by, create_time, remark) VALUES
(102, 'YS202611300003', 100, '整车', 12.000, 12.000, NULL, NULL, NULL, NULL, '20', '0', 'admin', sysdate(), '演示运单（待提货，等待派车）');

INSERT INTO tms_shipment_load (load_id, shipment_id, order_id, order_detail_id, order_no, goods_name, package_type, load_qty, unit, create_time) VALUES
(102, 102, 102, 104, 'TMS20261130003', '聚合 MDI', '吨桶', 12.000, '吨', sysdate());

-- ----------------------------
-- 运单流转日志（时间轴演示数据）
-- 说明：与服务端运行期写入的日志同构（action ∈ create/accept/assign/pickup/pod/pod_audit），
--      用于管理端「流转记录」抽屉与 H5 运单详情的时间轴演示。
-- ----------------------------
DELETE FROM tms_shipment_log;

INSERT INTO tms_shipment_log (shipment_id, shipment_no, action, from_status, to_status, content, operator, create_time) VALUES
(100, 'YS202611300001', 'create', NULL, '20', '由订单 TMS20261130004 创建运单，共 1 项货品、载货 18，计划总量 18', 'admin', '2026-11-29 07:50:00'),
(100, 'YS202611300001', 'accept', '20', '20', '承运商接单', 'carrier01', '2026-11-29 07:55:00'),
(100, 'YS202611300001', 'assign', '20', '20', '录入派车信息：司机张伟(13900001111)，车辆浙B12345，司机电话13900001111', 'carrier01', '2026-11-29 08:05:00'),
(100, 'YS202611300001', 'pickup', '20', '30', '提货确认：公司磅单号 GS-20261130-1001，发货时间 2026-11-29 08:20:00', 'carrier01', '2026-11-29 08:20:00'),
(100, 'YS202611300001', 'pod', '30', '30', '提交回单：签收数量 17.82 吨，公司磅单号 GS-20261130-1001', 'carrier01', '2026-11-30 09:50:00'),
(100, 'YS202611300001', 'pod_audit', '30', '40', '回单审核通过：签收数量 17.82 吨，审核意见：磅单核对无误，数量与客户签收一致', 'admin', '2026-11-30 10:15:00'),
(101, 'YS202611300002', 'create', NULL, '20', '由订单 TMS20261130005 创建运单，共 1 项货品、载货 25，计划总量 25', 'admin', '2026-11-30 06:40:00'),
(101, 'YS202611300002', 'accept', '20', '20', '承运商接单', 'carrier01', '2026-11-30 06:50:00'),
(101, 'YS202611300002', 'assign', '20', '20', '录入派车信息：司机李强(13900002222)，车辆浙B67890，司机电话13900002222', 'carrier01', '2026-11-30 07:10:00'),
(101, 'YS202611300002', 'pickup', '20', '30', '提货确认：公司磅单号 GS-20261130-1002，发货时间 2026-11-30 07:40:00', 'carrier01', '2026-11-30 07:40:00'),
(101, 'YS202611300002', 'pod', '30', '30', '提交回单：签收数量 24.5 吨，公司磅单号 GS-20261130-1002', 'carrier01', '2026-11-30 16:05:00'),
(102, 'YS202611300003', 'create', NULL, '20', '由订单 TMS20261130003 创建运单，共 1 项货品、载货 12，计划总量 12', 'admin', '2026-11-30 11:00:00');
