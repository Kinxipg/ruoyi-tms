-- ----------------------------------------------------------------------------
-- 若依 TMS：表单 Schema 出厂种子（由 tools/gen_schema_seed.py 自动生成，请勿手改）
--
-- 作用：把仓库里的 schemas_data/*.yaml 镜像成「数据库在线版本 v1」，
--       使侧车 registry 的「DB 优先、YAML 兜底」在全新库上开箱即用。
-- 生成时间基线：driver@455d41117551,order@574eb01f8391,shipment@91220ecf3b51,vehicle@0dd12766102c
-- 重新生成：python tools/gen_schema_seed.py
-- ----------------------------------------------------------------------------

SET NAMES utf8mb4;

DELETE FROM tms_form_schema WHERE form_key IN ('driver','order','shipment','vehicle') AND create_by = 'bootstrap';

INSERT INTO tms_form_schema
  (form_key, form_title, version, status, gray_ratio, yaml_content, remark, online_time, create_by)
VALUES
  ('driver', '驾驶员信息', 1, 'online', 0, '# 驾驶员档案表单 schema（管理端 tms/driver 新增/编辑弹窗）
# 新增表单只需再加一份 YAML，抽取与校验代码零改动。
formKey: driver
title: 驾驶员信息
routePath: /tms/driver
keywords:
  - 驾驶员
  - 司机
  - 驾驶证
  - 准驾车型
  - 准驾
  - 身份证
  - 手机号
  - 司机档案
fields:
  - prop: carrierId
    label: 承运商
    type: select
    required: true
    fillable: false
    hint: 归属承运商，由页面上下文决定，AI 不回填外键

  - prop: driverName
    label: 姓名
    type: text
    required: true
    hint: 驾驶员真实姓名，2~15 个汉字
    maxLen: 30

  - prop: phone
    label: 手机号
    type: phone
    required: true
    sensitive: true
    hint: 11 位手机号

  - prop: idCard
    label: 身份证号
    type: idcard
    required: true
    sensitive: true
    hint: 18 位居民身份证号

  - prop: licenseNo
    label: 驾驶证号
    type: text
    required: true
    hint: 驾驶证档案编号/证号，通常与身份证号一致
    maxLen: 32

  - prop: licenseType
    label: 准驾车型
    type: select
    required: true
    enum: [A1, A2, B2, C1]
    hint: 只能是 A1/A2/B2/C1

  - prop: licenseExpire
    label: 驾驶证有效期
    type: date
    hint: 到期日期，归一化为 YYYY-MM-DD

  - prop: defaultVehicleId
    label: 默认车辆
    type: datasource
    provider: vehicle
    parent: carrierId
    hint: 说车牌号即可，只在当前承运商的车里检索；同号不同车时给候选让人选

  - prop: idCardImg
    label: 身份证照片
    type: attachment
    fillable: false
    accept: .jpg,.jpeg,.png,.pdf
    recognizer: idcard
    extractTo: idCard
    hint: 上传身份证正反面照片，识别出的号码会带进「身份证号」（需人工确认）

  - prop: licenseImg
    label: 驾驶证照片
    type: attachment
    fillable: false
    accept: .jpg,.jpeg,.png,.pdf
    recognizer: license
    extractTo: licenseNo
    hint: 上传驾驶证照片，识别结果带进「驾驶证号」

  - prop: status
    label: 状态
    type: select
    fillable: false
    enum: ["0", "1"]
    hint: 0 正常 / 1 停用，默认正常

  - prop: remark
    label: 备注
    type: textarea
    hint: 可选补充说明
    maxLen: 200
', '出厂种子（镜像 schemas_data/driver.yaml）', NOW(), 'bootstrap');

INSERT INTO tms_form_schema
  (form_key, form_title, version, status, gray_ratio, yaml_content, remark, online_time, create_by)
VALUES
  ('order', '订单信息', 1, 'online', 0, '# 订单表单 schema（管理端 tms/order 新增/编辑弹窗）
# 说明：省/市/区既可由页面上的「智能解析」按钮拆分，也可由助手按 datasource 级联
#      （region:province → region:city → region:district，逐级带 parent 已选值）回填。
formKey: order
title: 订单信息
routePath: /tms/order
keywords:
  - 订单
  - 客户
  - 联系人
  - 发货地址
  - 收货地址
  - 起运地
  - 目的地
  - 托运
  - 货物
  - 明细
fields:
  - prop: orderNo
    label: 订单号
    type: text
    fillable: false
    hint: 留空由系统按 TMS+时间+序列 自动生成，AI 不生成单号

  - prop: customerName
    label: 客户名称
    type: text
    required: true
    hint: 货主/客户公司全称，2~100 字
    maxLen: 100

  - prop: contactPerson
    label: 联系人
    type: text
    hint: 客户方联系人姓名
    maxLen: 30

  - prop: contactPhone
    label: 联系电话
    type: phone
    sensitive: true
    hint: 11 位手机号或带区号座机

  - prop: shipAddressText
    label: 发货地址
    type: textarea
    hint: 完整发货地址（省+市+区+街道门牌），填入后点右侧「智能解析」拆分
    maxLen: 200

  - prop: recvAddressText
    label: 收货地址
    type: textarea
    hint: 完整收货地址（省+市+区+街道门牌），填入后点右侧「智能解析」拆分
    maxLen: 200

  # FR13 省市区级联：parent 指向上一级 prop，检索时自动带 parentValue
  - prop: shipProvince
    label: 发货省份
    type: datasource
    provider: region:province
    required: true
    hint: 说「浙江」或「浙江省」即可

  - prop: shipCity
    label: 发货城市
    type: datasource
    provider: region:city
    parent: shipProvince
    required: true
    hint: 说「宁波」或「宁波市」即可

  - prop: shipDistrict
    label: 发货区县
    type: datasource
    provider: region:district
    parent: shipCity
    hint: 说「北仑」或「北仑区」即可

  - prop: recvProvince
    label: 收货省份
    type: datasource
    provider: region:province
    required: true
    hint: 说「江苏」或「江苏省」即可

  - prop: recvCity
    label: 收货城市
    type: datasource
    provider: region:city
    parent: recvProvince
    required: true
    hint: 说「苏州」或「苏州市」即可

  - prop: recvDistrict
    label: 收货区县
    type: datasource
    provider: region:district
    parent: recvCity
    hint: 说「工业园区」即可

  # FR15 明细行：一句话里的「苹果 20 箱、香蕉 5 箱」要拆成两行，不能拼成一个字符串
  - prop: orderDetailList
    label: 货物明细
    type: array
    required: true
    hint: 一行一个货品，货品名称与计划数量必填
    items:
      - prop: materialCode
        label: 物料编码
        type: text
        maxLen: 32
      - prop: goodsName
        label: 货品名称
        type: text
        required: true
        maxLen: 64
      - prop: packageType
        label: 包装类型
        type: dict
        dictType: tms_package_type
        enum:
          # 与 sys_dict_data(tms_package_type) 的 dict_label 保持一致
          - 吨桶
          - 打托
          - 袋装
        maxLen: 32
      - prop: planQty
        label: 计划数量
        type: number
        required: true
      - prop: unit
        label: 单位
        type: text
        maxLen: 8
', '出厂种子（镜像 schemas_data/order.yaml）', NOW(), 'bootstrap');

INSERT INTO tms_form_schema
  (form_key, form_title, version, status, gray_ratio, yaml_content, remark, online_time, create_by)
VALUES
  ('shipment', '运单信息', 1, 'online', 0, '# 运单（配载建单）schema（管理端 tms/shipment/create 页）
# FR16 样本：运输类型走 sys_dict 字典，AI 只说人话（整车/零担），值由字典翻译成 code。
formKey: shipment
title: 运单信息
routePath: /tms/shipment/create
keywords:
  - 运单
  - 派车
  - 调度
  - 装车
  - 承运商
  - 运输类型
  - 配载
fields:
  - prop: carrierId
    label: 承运商
    type: datasource
    provider: carrier
    required: true
    hint: 说承运商名称即可（如「顺丰」），系统按名称检索后回填承运商主键

  - prop: transportType
    label: 运输类型
    type: dict
    dictType: tms_transport_type
    # 候选值写在这里只用于「从人话里认词」，真正落库的值仍由 lookup 按 dictType 查 sys_dict_data
    enum:
      - 整车
      - 零担
      - 拼车
    required: true
    hint: 说整车/零担/拼车，系统按字典翻译成字典值

  - prop: planTotalWeight
    label: 计划总重量
    type: number
    hint: 单位吨，只填数字

  - prop: remark
    label: 备注
    type: textarea
    maxLen: 200
', '出厂种子（镜像 schemas_data/shipment.yaml）', NOW(), 'bootstrap');

INSERT INTO tms_form_schema
  (form_key, form_title, version, status, gray_ratio, yaml_content, remark, online_time, create_by)
VALUES
  ('vehicle', '车辆信息', 1, 'online', 0, '# 车辆档案表单 schema（管理端 tms/vehicle 新增/编辑弹窗）
formKey: vehicle
title: 车辆信息
routePath: /tms/vehicle
keywords:
  - 车辆
  - 车牌
  - 号牌
  - 载重
  - 车型
  - 货车
  - 牵引车
  - 行驶证
  - 道路运输证
fields:
  - prop: carrierId
    label: 承运商
    type: select
    required: true
    fillable: false
    hint: 归属承运商，由页面上下文决定，AI 不回填外键

  - prop: plateNo
    label: 车牌号
    type: plate
    required: true
    hint: 普通 7 位或新能源 8 位车牌

  - prop: plateType
    label: 号牌类型
    type: select
    enum: [蓝牌, 黄牌, 新能源, 挂车]
    hint: 蓝牌/黄牌/新能源/挂车，可留空由系统按车牌判定

  - prop: vehicleType
    label: 车型
    type: text
    required: true
    hint: 如 重型半挂牵引车 / 重型厢式货车 / 中型普通货车
    maxLen: 40

  - prop: lengthM
    label: 车长(米)
    type: number
    hint: 车厢长度，单位米

  - prop: loadTon
    label: 载重(吨)
    type: number
    required: true
    hint: 核定载质量，单位吨

  - prop: ownerName
    label: 车主
    type: text
    hint: 车辆所有人，个人或单位名称
    maxLen: 60

  - prop: roadTransportNo
    label: 道路运输证号
    type: text
    hint: 交运管编号
    maxLen: 40

  - prop: insuranceExpire
    label: 保险到期
    type: date
    hint: 保险到期日期，归一化为 YYYY-MM-DD

  - prop: status
    label: 状态
    type: select
    fillable: false
    enum: ["0", "1"]
    hint: 0 正常 / 1 停用
', '出厂种子（镜像 schemas_data/vehicle.yaml）', NOW(), 'bootstrap');

