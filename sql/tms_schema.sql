-- ----------------------------------------------------------------------------
-- 若依 TMS 阶段一：建表脚本
-- 库：ry-vue   字符集：utf8mb4
-- 执行：mysql --host=127.0.0.1 -P3307 -uroot -p123456 ry-vue < sql/tms_schema.sql
-- 说明：所有业务表统一带 create_by/create_time/update_by/update_time/remark/del_flag
--       金额/数量一律 decimal，禁止 float/double；del_flag '0' 存在 '2' 删除
-- ----------------------------------------------------------------------------

SET NAMES utf8mb4;
SET FOREIGN_KEY_CHECKS = 0;

-- ----------------------------
-- 1、承运商表
-- ----------------------------
DROP TABLE IF EXISTS tms_carrier;
CREATE TABLE tms_carrier (
  carrier_id      bigint(20)      NOT NULL AUTO_INCREMENT COMMENT '承运商ID',
  carrier_name    varchar(100)    NOT NULL                COMMENT '承运商名称',
  carrier_code    varchar(50)     NOT NULL                COMMENT '承运商编码',
  contact_person  varchar(50)     DEFAULT ''              COMMENT '联系人',
  contact_phone   varchar(20)     DEFAULT ''              COMMENT '联系电话',
  email           varchar(100)    DEFAULT ''              COMMENT '邮箱',
  address         varchar(200)    DEFAULT ''              COMMENT '地址',
  license_no      varchar(50)     DEFAULT ''              COMMENT '道路运输经营许可证号',
  license_file    varchar(255)    DEFAULT ''              COMMENT '许可证附件',
  contract_start  date            DEFAULT NULL            COMMENT '合同开始日期',
  contract_end    date            DEFAULT NULL            COMMENT '合同结束日期',
  settle_type     varchar(20)     DEFAULT '月结'          COMMENT '结算方式（月结/现结/预付）',
  tax_rate        decimal(5,2)    DEFAULT 9.00            COMMENT '税率(%)',
  invoice_type    varchar(20)     DEFAULT '增值税专用发票' COMMENT '票种',
  login_name      varchar(30)     NOT NULL                COMMENT '登录账号',
  password        varchar(100)    NOT NULL                COMMENT '登录密码（BCrypt）',
  status          char(1)         DEFAULT '0'             COMMENT '状态（0正常 1停用）',
  del_flag        char(1)         DEFAULT '0'             COMMENT '删除标志（0存在 2删除）',
  create_by       varchar(64)     DEFAULT ''              COMMENT '创建者',
  create_time     datetime        DEFAULT NULL            COMMENT '创建时间',
  update_by       varchar(64)     DEFAULT ''              COMMENT '更新者',
  update_time     datetime        DEFAULT NULL            COMMENT '更新时间',
  remark          varchar(500)    DEFAULT NULL            COMMENT '备注',
  PRIMARY KEY (carrier_id),
  UNIQUE KEY uk_carrier_code (carrier_code),
  UNIQUE KEY uk_carrier_login (login_name)
) ENGINE=InnoDB AUTO_INCREMENT=100 COMMENT = '承运商信息表';

-- ----------------------------
-- 2、司机档案表
-- ----------------------------
DROP TABLE IF EXISTS tms_driver;
CREATE TABLE tms_driver (
  driver_id          bigint(20)   NOT NULL AUTO_INCREMENT COMMENT '司机ID',
  carrier_id         bigint(20)   NOT NULL                COMMENT '所属承运商ID',
  driver_name        varchar(50)  NOT NULL                COMMENT '司机姓名',
  phone              varchar(20)  NOT NULL                COMMENT '手机号',
  id_card            varchar(18)  DEFAULT ''              COMMENT '身份证号',
  id_card_img        varchar(255) DEFAULT ''              COMMENT '身份证照片',
  license_no         varchar(30)  DEFAULT ''              COMMENT '驾驶证号',
  license_img        varchar(255) DEFAULT ''              COMMENT '驾驶证照片',
  license_type       varchar(10)  DEFAULT ''              COMMENT '准驾车型（A1/A2/B2/C1）',
  license_expire     date         DEFAULT NULL            COMMENT '驾驶证有效期',
  default_vehicle_id bigint(20)   DEFAULT NULL            COMMENT '默认车辆ID',
  status             char(1)      DEFAULT '0'             COMMENT '状态（0正常 1停用）',
  del_flag           char(1)      DEFAULT '0'             COMMENT '删除标志（0存在 2删除）',
  create_by          varchar(64)  DEFAULT ''              COMMENT '创建者',
  create_time        datetime     DEFAULT NULL            COMMENT '创建时间',
  update_by          varchar(64)  DEFAULT ''              COMMENT '更新者',
  update_time        datetime     DEFAULT NULL            COMMENT '更新时间',
  remark             varchar(500) DEFAULT NULL            COMMENT '备注',
  PRIMARY KEY (driver_id),
  KEY idx_driver_carrier (carrier_id)
) ENGINE=InnoDB AUTO_INCREMENT=100 COMMENT = '司机档案表';

-- ----------------------------
-- 3、车辆档案表
-- ----------------------------
DROP TABLE IF EXISTS tms_vehicle;
CREATE TABLE tms_vehicle (
  vehicle_id        bigint(20)   NOT NULL AUTO_INCREMENT COMMENT '车辆ID',
  carrier_id        bigint(20)   NOT NULL                COMMENT '所属承运商ID',
  plate_no          varchar(20)  NOT NULL                COMMENT '车牌号',
  plate_type        varchar(20)  DEFAULT ''              COMMENT '号牌类型',
  vehicle_type      varchar(50)  DEFAULT ''              COMMENT '车型',
  length_m          decimal(6,2) DEFAULT NULL            COMMENT '车长（米）',
  load_ton          decimal(10,2) DEFAULT NULL           COMMENT '核定载重（吨）',
  owner_name        varchar(50)  DEFAULT ''              COMMENT '所有人',
  road_transport_no varchar(50)  DEFAULT ''              COMMENT '道路运输证号',
  insurance_expire  date         DEFAULT NULL            COMMENT '保险到期日',
  status            char(1)      DEFAULT '0'             COMMENT '状态（0正常 1停用）',
  del_flag          char(1)      DEFAULT '0'             COMMENT '删除标志（0存在 2删除）',
  create_by         varchar(64)  DEFAULT ''              COMMENT '创建者',
  create_time       datetime     DEFAULT NULL            COMMENT '创建时间',
  update_by         varchar(64)  DEFAULT ''              COMMENT '更新者',
  update_time       datetime     DEFAULT NULL            COMMENT '更新时间',
  remark            varchar(500) DEFAULT NULL            COMMENT '备注',
  PRIMARY KEY (vehicle_id),
  KEY idx_vehicle_carrier (carrier_id),
  KEY idx_vehicle_plate (plate_no)
) ENGINE=InnoDB AUTO_INCREMENT=100 COMMENT = '车辆档案表';

-- ----------------------------
-- 4、订单主表
-- ----------------------------
DROP TABLE IF EXISTS tms_order;
CREATE TABLE tms_order (
  order_id        bigint(20)    NOT NULL AUTO_INCREMENT COMMENT '订单ID',
  order_no        varchar(32)   NOT NULL                COMMENT '订单号',
  source_type     varchar(20)   DEFAULT '0'             COMMENT '订单来源（0手工录入 1API对接 2ERP导入）',
  customer_name   varchar(100)  DEFAULT ''              COMMENT '客户名称',
  ship_province   varchar(50)   DEFAULT ''              COMMENT '发货省',
  ship_city       varchar(50)   DEFAULT ''              COMMENT '发货市',
  ship_district   varchar(50)   DEFAULT ''              COMMENT '发货区县',
  ship_address    varchar(200)  DEFAULT ''              COMMENT '发货详细地址',
  recv_province   varchar(50)   DEFAULT ''              COMMENT '收货省',
  recv_city       varchar(50)   DEFAULT ''              COMMENT '收货市',
  recv_district   varchar(50)   DEFAULT ''              COMMENT '收货区县',
  recv_address    varchar(200)  DEFAULT ''              COMMENT '收货详细地址',
  contact_person  varchar(50)   DEFAULT ''              COMMENT '收货联系人',
  contact_phone   varchar(20)   DEFAULT ''              COMMENT '收货联系电话',
  distance_km     decimal(10,2) DEFAULT NULL            COMMENT '运距（公里）',
  dispatch_status char(1)       DEFAULT '0'             COMMENT '调度状态（0待调度 1部分调度 2完全调度）',
  del_flag        char(1)       DEFAULT '0'             COMMENT '删除标志（0存在 2删除）',
  create_by       varchar(64)   DEFAULT ''              COMMENT '创建者',
  create_time     datetime      DEFAULT NULL            COMMENT '创建时间',
  update_by       varchar(64)   DEFAULT ''              COMMENT '更新者',
  update_time     datetime      DEFAULT NULL            COMMENT '更新时间',
  remark          varchar(500)  DEFAULT NULL            COMMENT '备注',
  PRIMARY KEY (order_id),
  UNIQUE KEY uk_order_no (order_no),
  KEY idx_order_dispatch (dispatch_status)
) ENGINE=InnoDB AUTO_INCREMENT=100 COMMENT = '订单主表';

-- ----------------------------
-- 5、订单明细表
-- ----------------------------
DROP TABLE IF EXISTS tms_order_detail;
CREATE TABLE tms_order_detail (
  detail_id      bigint(20)    NOT NULL AUTO_INCREMENT COMMENT '明细ID',
  order_id       bigint(20)    NOT NULL                COMMENT '订单ID',
  material_code  varchar(50)   DEFAULT ''              COMMENT '物料编码',
  goods_name     varchar(100)  NOT NULL                COMMENT '货品名称',
  package_type   varchar(20)   DEFAULT ''              COMMENT '包装类型（吨桶/打托/袋装）',
  plan_qty       decimal(14,3) NOT NULL DEFAULT 0.000  COMMENT '计划数量',
  dispatched_qty decimal(14,3) NOT NULL DEFAULT 0.000  COMMENT '已配载数量',
  unit           varchar(20)   DEFAULT ''              COMMENT '单位',
  create_by      varchar(64)   DEFAULT ''              COMMENT '创建者',
  create_time    datetime      DEFAULT NULL            COMMENT '创建时间',
  update_by      varchar(64)   DEFAULT ''              COMMENT '更新者',
  update_time    datetime      DEFAULT NULL            COMMENT '更新时间',
  remark         varchar(500)  DEFAULT NULL            COMMENT '备注',
  PRIMARY KEY (detail_id),
  KEY idx_detail_order (order_id)
) ENGINE=InnoDB AUTO_INCREMENT=100 COMMENT = '订单明细表';

-- ----------------------------
-- 6、运单表（含司机/车辆快照）
-- ----------------------------
DROP TABLE IF EXISTS tms_shipment;
CREATE TABLE tms_shipment (
  shipment_id       bigint(20)    NOT NULL AUTO_INCREMENT COMMENT '运单ID',
  shipment_no       varchar(32)   NOT NULL                COMMENT '运单号',
  carrier_id        bigint(20)    NOT NULL                COMMENT '承运商ID',
  transport_type    varchar(20)   DEFAULT ''              COMMENT '运输类型（整车/零担/拼车）',
  plan_ship_qty     decimal(14,3) NOT NULL DEFAULT 0.000  COMMENT '计划发货数量合计',
  plan_total_weight decimal(14,3) DEFAULT NULL  COMMENT '计划总重量(为空或0时按计划发货量plan_ship_qty兜底)',
  driver_id         bigint(20)    DEFAULT NULL            COMMENT '司机ID',
  driver_name       varchar(50)   DEFAULT ''              COMMENT '司机姓名（快照）',
  driver_phone      varchar(20)   DEFAULT ''              COMMENT '司机电话（快照）',
  driver_id_card    varchar(18)   DEFAULT ''              COMMENT '司机身份证号（快照）',
  driver_license_no varchar(30)   DEFAULT ''              COMMENT '驾驶证号（快照）',
  vehicle_id        bigint(20)    DEFAULT NULL            COMMENT '车辆ID',
  plate_no          varchar(20)   DEFAULT ''              COMMENT '车牌号（快照）',
  vehicle_type      varchar(50)   DEFAULT ''              COMMENT '车型（快照）',
  ship_time         datetime      DEFAULT NULL            COMMENT '提货时间',
  sign_qty          decimal(14,3) DEFAULT NULL            COMMENT '签收数量',
  sign_time         datetime      DEFAULT NULL            COMMENT '签收时间',
  status            char(2)       DEFAULT '20'            COMMENT '运单状态（20待提货 30运输中 40已签收）',
  company_pod_no    varchar(50)   DEFAULT ''              COMMENT '公司回单号',
  pickup_photo      varchar(255)  DEFAULT NULL            COMMENT '提货磅单图片',
  del_flag          char(1)       DEFAULT '0'             COMMENT '删除标志（0存在 2删除）',
  create_by         varchar(64)   DEFAULT ''              COMMENT '创建者',
  create_time       datetime      DEFAULT NULL            COMMENT '创建时间',
  update_by         varchar(64)   DEFAULT ''              COMMENT '更新者',
  update_time       datetime      DEFAULT NULL            COMMENT '更新时间',
  remark            varchar(500)  DEFAULT NULL            COMMENT '备注',
  PRIMARY KEY (shipment_id),
  UNIQUE KEY uk_shipment_no (shipment_no),
  KEY idx_shipment_carrier (carrier_id),
  KEY idx_shipment_status (status)
) ENGINE=InnoDB AUTO_INCREMENT=100 COMMENT = '运单表';

-- ----------------------------
-- 7、运单配载明细表（运单 ↔ 订单明细）
-- ----------------------------
DROP TABLE IF EXISTS tms_shipment_load;
CREATE TABLE tms_shipment_load (
  load_id         bigint(20)    NOT NULL AUTO_INCREMENT COMMENT '配载ID',
  shipment_id     bigint(20)    NOT NULL                COMMENT '运单ID',
  order_id        bigint(20)    NOT NULL                COMMENT '订单ID',
  order_detail_id bigint(20)    NOT NULL                COMMENT '订单明细ID',
  order_no        varchar(32)   DEFAULT ''              COMMENT '订单号（冗余展示）',
  goods_name      varchar(100)  DEFAULT ''              COMMENT '货品名称（冗余展示）',
  package_type    varchar(20)   DEFAULT ''              COMMENT '包装类型（冗余展示）',
  load_qty        decimal(14,3) NOT NULL DEFAULT 0.000  COMMENT '配载数量',
  unit            varchar(20)   DEFAULT ''              COMMENT '单位',
  create_time     datetime      DEFAULT NULL            COMMENT '创建时间',
  PRIMARY KEY (load_id),
  KEY idx_load_shipment (shipment_id),
  KEY idx_load_detail (order_detail_id),
  KEY idx_load_order (order_id)
) ENGINE=InnoDB AUTO_INCREMENT=100 COMMENT = '运单配载明细表';

-- ----------------------------
-- 8、磅单记录表
-- ----------------------------
DROP TABLE IF EXISTS tms_pod_record;
CREATE TABLE tms_pod_record (
  pod_id          bigint(20)    NOT NULL AUTO_INCREMENT COMMENT '磅单ID',
  shipment_id     bigint(20)    NOT NULL                COMMENT '运单ID',
  shipment_no     varchar(32)   DEFAULT ''              COMMENT '运单号（冗余展示）',
  sign_photo      varchar(255)  DEFAULT ''              COMMENT '签收单照片',
  reweight_photo  varchar(255)  DEFAULT ''              COMMENT '过磅单照片',
  sign_qty        decimal(14,3) DEFAULT NULL            COMMENT '签收数量',
  company_pod_no  varchar(50)   DEFAULT ''              COMMENT '公司回单号',
  submit_time     datetime      DEFAULT NULL            COMMENT '提交时间',
  audit_status    char(1)       DEFAULT '0'             COMMENT '审核状态（0待审核 1通过 2驳回）',
  audit_remark    varchar(500)  DEFAULT ''              COMMENT '审核意见',
  audit_by        varchar(64)   DEFAULT ''              COMMENT '审核人',
  audit_time      datetime      DEFAULT NULL            COMMENT '审核时间',
  del_flag        char(1)       DEFAULT '0'             COMMENT '删除标志（0存在 2删除）',
  create_by       varchar(64)   DEFAULT ''              COMMENT '创建者',
  create_time     datetime      DEFAULT NULL            COMMENT '创建时间',
  update_by       varchar(64)   DEFAULT ''              COMMENT '更新者',
  update_time     datetime      DEFAULT NULL            COMMENT '更新时间',
  remark          varchar(500)  DEFAULT NULL            COMMENT '备注',
  PRIMARY KEY (pod_id),
  UNIQUE KEY uk_pod_shipment (shipment_id)
) ENGINE=InnoDB AUTO_INCREMENT=100 COMMENT = '磅单记录表';

SET FOREIGN_KEY_CHECKS = 1;
