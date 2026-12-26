import { TmsError } from './client.js';
import { TMS_TOOL_PERMISSIONS } from './permissions.js';
import {
  carrierBrief,
  detailBrief,
  driverBrief,
  orderBrief,
  orderDetail,
  podBrief,
  shipmentBrief,
  shipmentDetail,
  vehicleBrief,
  textOf,
  ORDER_DISPATCH_STATUS,
  SHIPMENT_STATUS,
  POD_AUDIT_STATUS,
  DICTIONARY,
} from './dict.js';

const STATUS_ENUM = {
  type: 'string',
  enum: ['0', '1', '2'],
  description: '订单调度状态：0 待调度 / 1 部分调度 / 2 完全调度（字符串）',
};

function requireId(value, name) {
  const num = Number(value);
  if (!Number.isInteger(num) || num <= 0) throw new TmsError(`参数 ${name} 必须是正整数 ID，收到：${value}`);
  return num;
}

function toNumber(value) {
  if (value === undefined || value === null || value === '') return null;
  const num = Number(value);
  if (!Number.isFinite(num)) throw new TmsError(`数量必须是数字，收到：${value}`);
  return num;
}

function normalizeTransportType(value) {
  if (value === undefined || value === null || value === '') return '整车';
  const text = String(value).trim();
  const mapped = { '1': '整车', '2': '零担', '3': '拼车' }[text] || text;
  if (!['整车', '零担', '拼车'].includes(mapped)) throw new TmsError('transportType 只能是 整车 / 零担 / 拼车');
  return mapped;
}

function pageOf(params = {}) {
  const pageNum = Math.max(1, Number(params.pageNum || 1) || 1);
  const pageSize = Math.min(50, Math.max(1, Number(params.pageSize || 20) || 20));
  return { pageNum, pageSize };
}

function stepsOf(logs = []) {
  return (logs || [])
    .slice(0, 40)
    .map((log) => ({
      action: log.action,
      fromStatus: log.fromStatus,
      toStatus: log.toStatus,
      content: log.content,
      operator: log.operator,
      time: log.createTime,
    }));
}

export function registerTmsTools(registry, { client, config, logger = console }) {
  const carriersText = config.tms.carriers
    .map((c) => `${c.carrierId}=${c.carrierName}`)
    .join('，');

  /* ------------------------------------------------------------------ 查询 */

  registry.register({
    name: 'tms_overview',
    label: 'TMS 总览',
    category: 'query',
    permission: 'read',
    description:
      '查询 TMS 全局概况：订单/运单/磅单按状态的数量、承运商列表、司机与车辆数量、后端连通性。回答“整体情况如何”“有什么待处理”时先调用它。',
    parameters: { type: 'object', properties: {}, additionalProperties: false },
    handler: async () => {
      const startedAt = Date.now();
      const statusCount = (path, field, statuses) => Promise.all(
        statuses.map((status) => client.adminRows(path, { pageNum: 1, pageSize: 1, [field]: status })),
      );
      const [orderStatus, shipmentStatus, podStatus, orderTotal, shipmentTotal, podTotal,
        carriers, driverTotal, driverEnabled, vehicleTotal, vehicleEnabled, pendingPods] = await Promise.all([
        statusCount('/tms/order/list', 'dispatchStatus', Object.keys(ORDER_DISPATCH_STATUS)),
        statusCount('/tms/shipment/list', 'status', Object.keys(SHIPMENT_STATUS)),
        statusCount('/tms/pod/list', 'auditStatus', Object.keys(POD_AUDIT_STATUS)),
        client.adminRows('/tms/order/list', { pageNum: 1, pageSize: 1 }),
        client.adminRows('/tms/shipment/list', { pageNum: 1, pageSize: 1 }),
        client.adminRows('/tms/pod/list', { pageNum: 1, pageSize: 1 }),
        client.adminRows('/tms/carrier/list', { pageNum: 1, pageSize: 100 }),
        client.adminRows('/tms/driver/list', { pageNum: 1, pageSize: 1 }),
        client.adminRows('/tms/driver/list', { pageNum: 1, pageSize: 1, status: '0' }),
        client.adminRows('/tms/vehicle/list', { pageNum: 1, pageSize: 1 }),
        client.adminRows('/tms/vehicle/list', { pageNum: 1, pageSize: 1, status: '0' }),
        client.adminRows('/tms/pod/list', { pageNum: 1, pageSize: 10, auditStatus: '0' }),
      ]);
      const byStatus = (statuses, results, dict) => statuses
        .map((status, i) => ({ status, count: results[i].total, statusText: textOf(dict, status) }))
        .filter((item) => item.count > 0);
      return {
        backend: { baseUrl: client.baseUrl, latencyMs: Date.now() - startedAt },
        orders: {
          total: orderTotal.total,
          byStatus: byStatus(Object.keys(ORDER_DISPATCH_STATUS), orderStatus, ORDER_DISPATCH_STATUS),
        },
        shipments: {
          total: shipmentTotal.total,
          byStatus: byStatus(Object.keys(SHIPMENT_STATUS), shipmentStatus, SHIPMENT_STATUS),
        },
        pods: {
          total: podTotal.total,
          pendingAudit: pendingPods.total,
          pendingList: pendingPods.rows.map(podBrief),
        },
        carriers: {
          total: carriers.total,
          items: carriers.rows.map(carrierBrief),
        },
        drivers: { total: driverTotal.total, enabled: driverEnabled.total },
        vehicles: { total: vehicleTotal.total, enabled: vehicleEnabled.total },
        dictionary: DICTIONARY,
      };
    },
  });

  registry.register({
    name: 'order_list',
    label: '订单列表',
    category: 'query',
    permission: 'read',
    description:
      '分页查询运输订单。可按调度状态过滤，可按订单号或客户名关键词搜索。返回订单主信息（不含明细，明细请用 order_get）。',
    parameters: {
      type: 'object',
      properties: {
        status: STATUS_ENUM,
        keyword: { type: 'string', description: '订单号或客户名称关键词' },
        pageNum: { type: 'integer', minimum: 1, description: '页码，默认 1' },
        pageSize: { type: 'integer', minimum: 1, maximum: 50, description: '每页条数，默认 20' },
      },
      additionalProperties: false,
    },
    handler: async (args) => {
      const { pageNum, pageSize } = pageOf(args);
      const query = { pageNum, pageSize, dispatchStatus: args.status };
      if (args.keyword) {
        if (/^[A-Za-z0-9_-]+$/.test(args.keyword)) query.orderNo = args.keyword;
        else query.customerName = args.keyword;
      }
      const { rows, total } = await client.adminRows('/tms/order/list', query);
      return { total, pageNum, pageSize, rows: rows.map(orderBrief) };
    },
  });

  registry.register({
    name: 'order_get',
    label: '订单详情',
    category: 'query',
    permission: 'read',
    description: '按订单 ID 查询订单详情与全部货品明细（含每条的已配载量与剩余可配载量 remainQty）。配载前必须调用。',
    parameters: {
      type: 'object',
      properties: { orderId: { type: 'integer', description: '订单 ID，如 100' } },
      required: ['orderId'],
      additionalProperties: false,
    },
    handler: async (args) => {
      const orderId = requireId(args.orderId, 'orderId');
      const data = await client.adminData(`/tms/order/${orderId}`);
      if (!data) throw new TmsError(`订单 ${orderId} 不存在或已删除`);
      return orderDetail(data);
    },
  });

  registry.register({
    name: 'dispatchable_orders',
    label: '可配载订单',
    category: 'query',
    permission: 'read',
    description:
      '查询所有仍有剩余可配载量的订单及其明细（含 remainQty）。做配载计划、批量调度前调用；可直接把返回的 orderDetailId 传给 shipment_create。',
    parameters: { type: 'object', properties: {}, additionalProperties: false },
    handler: async () => {
      const data = await client.adminData('/tms/order/dispatchable');
      const orders = Array.isArray(data) ? data : [];
      return {
        count: orders.length,
        orders: orders.slice(0, 30).map((order) => ({
          ...orderBrief(order),
          details: (order.orderDetailList || []).map(detailBrief).filter((d) => Number(d.remainQty) > 0),
        })),
        note: orders.length > 30 ? '仅返回前 30 个订单，可用 order_list 分页查看更多' : undefined,
      };
    },
  });

  registry.register({
    name: 'shipment_list',
    label: '运单列表',
    category: 'query',
    permission: 'read',
    description: '分页查询运单。可按状态（20 待提货 / 30 运输中 / 40 已签收）、承运商、运单号过滤。',
    parameters: {
      type: 'object',
      properties: {
        status: { type: 'string', enum: ['20', '30', '40'], description: '运单状态' },
        carrierId: { type: 'integer', description: `承运商 ID（${carriersText}）` },
        keyword: { type: 'string', description: '运单号关键词' },
        pageNum: { type: 'integer', minimum: 1 },
        pageSize: { type: 'integer', minimum: 1, maximum: 50 },
      },
      additionalProperties: false,
    },
    handler: async (args) => {
      const { pageNum, pageSize } = pageOf(args);
      const { rows, total } = await client.adminRows('/tms/shipment/list', {
        pageNum,
        pageSize,
        status: args.status,
        carrierId: args.carrierId ? Number(args.carrierId) : undefined,
        shipmentNo: args.keyword,
      });
      return { total, pageNum, pageSize, rows: rows.map(shipmentBrief) };
    },
  });

  registry.register({
    name: 'shipment_get',
    label: '运单详情',
    category: 'query',
    permission: 'read',
    description: '按运单 ID 查询详情、配载明细与完整流转时间轴。派车前先用它确认状态与所属承运商。',
    parameters: {
      type: 'object',
      properties: { shipmentId: { type: 'integer', description: '运单 ID，如 100' } },
      required: ['shipmentId'],
      additionalProperties: false,
    },
    handler: async (args) => {
      const shipmentId = requireId(args.shipmentId, 'shipmentId');
      const [payload, timeline] = await Promise.all([
        client.adminData(`/tms/shipment/${shipmentId}`),
        client.adminData(`/tms/shipment/${shipmentId}/timeline`).catch(() => []),
      ]);
      if (!payload || (!payload.shipment && !payload.shipmentId)) throw new TmsError(`运单 ${shipmentId} 不存在或已删除`);
      return { shipment: shipmentDetail(payload), timeline: stepsOf(Array.isArray(timeline) ? timeline : []) };
    },
  });

  registry.register({
    name: 'shipment_timeline',
    label: '运单时间轴',
    category: 'query',
    permission: 'read',
    description: '只查运单的完整流转时间轴（不拉运单详情），适合核对派车、提货、签收等节点。',
    parameters: {
      type: 'object',
      properties: { shipmentId: { type: 'integer', description: '运单 ID' } },
      required: ['shipmentId'],
      additionalProperties: false,
    },
    handler: async (args) => {
      const shipmentId = requireId(args.shipmentId, 'shipmentId');
      const timeline = await client.adminData(`/tms/shipment/${shipmentId}/timeline`);
      const rows = Array.isArray(timeline) ? timeline : [];
      return { shipmentId, count: rows.length, timeline: stepsOf(rows) };
    },
  });

  registry.register({
    name: 'pod_list',
    label: '回单列表',
    category: 'query',
    permission: 'read',
    description: '查询回单（磅单）。auditStatus=0 为待审核，1 通过，2 驳回；审核前先用它拿到 podId。',
    parameters: {
      type: 'object',
      properties: {
        auditStatus: { type: 'string', enum: ['0', '1', '2'], description: '审核状态，0 待审核' },
        keyword: { type: 'string', description: '运单号关键词' },
        pageNum: { type: 'integer', minimum: 1 },
        pageSize: { type: 'integer', minimum: 1, maximum: 50 },
      },
      additionalProperties: false,
    },
    handler: async (args) => {
      const { pageNum, pageSize } = pageOf(args);
      const { rows, total } = await client.adminRows('/tms/pod/list', {
        pageNum,
        pageSize,
        auditStatus: args.auditStatus,
        shipmentNo: args.keyword,
      });
      return { total, pageNum, pageSize, rows: rows.map(podBrief) };
    },
  });

  registry.register({
    name: 'pod_get',
    label: '回单详情',
    category: 'query',
    permission: 'read',
    description: '按回单 ID 查询回单详情（签收数量、照片地址、审核意见、提交时间）。',
    parameters: {
      type: 'object',
      properties: { podId: { type: 'integer', description: '回单 ID，如 101' } },
      required: ['podId'],
      additionalProperties: false,
    },
    handler: async (args) => {
      const podId = requireId(args.podId, 'podId');
      const data = await client.adminData(`/tms/pod/${podId}`);
      if (!data) throw new TmsError(`回单 ${podId} 不存在`);
      return podBrief(data);
    },
  });

  registry.register({
    name: 'carrier_list',
    label: '承运商列表',
    category: 'query',
    permission: 'read',
    description: `查询承运商（含司机数、车辆数）。当前工作台已配置登录账号的承运商：${carriersText}。`,
    parameters: { type: 'object', properties: {}, additionalProperties: false },
    handler: async () => {
      const { rows } = await client.adminRows('/tms/carrier/list', { pageNum: 1, pageSize: 100 });
      return {
        rows: rows.map(carrierBrief),
        configured: config.tms.carriers.map((c) => ({ carrierId: c.carrierId, carrierName: c.carrierName })),
      };
    },
  });

  registry.register({
    name: 'driver_list',
    label: '司机列表',
    category: 'query',
    permission: 'read',
    description: '查询司机，可按承运商过滤。派车时 driverId 必须属于运单的承运商。',
    parameters: {
      type: 'object',
      properties: { carrierId: { type: 'integer', description: `承运商 ID（${carriersText}）` } },
      additionalProperties: false,
    },
    handler: async (args) => {
      const { rows } = await client.adminRows('/tms/driver/list', {
        pageNum: 1,
        pageSize: 100,
        carrierId: args.carrierId ? Number(args.carrierId) : undefined,
      });
      return { rows: rows.filter((d) => String(d.status ?? '0') === '0').map(driverBrief) };
    },
  });

  registry.register({
    name: 'vehicle_list',
    label: '车辆列表',
    category: 'query',
    permission: 'read',
    description: '查询车辆，可按承运商过滤。派车时 vehicleId 必须属于运单的承运商。',
    parameters: {
      type: 'object',
      properties: { carrierId: { type: 'integer', description: `承运商 ID（${carriersText}）` } },
      additionalProperties: false,
    },
    handler: async (args) => {
      const { rows } = await client.adminRows('/tms/vehicle/list', {
        pageNum: 1,
        pageSize: 100,
        carrierId: args.carrierId ? Number(args.carrierId) : undefined,
      });
      return { rows: rows.filter((v) => String(v.status ?? '0') === '0').map(vehicleBrief) };
    },
  });

  /* ------------------------------------------------------------------ 写操作 */

  registry.register({
    name: 'order_create',
    label: '新建订单',
    category: 'dispatch',
    permission: 'write',
    description:
      '创建运输订单（一个客户、一个发运地址、一个收货地址，含 1~10 条货品明细）。订单号留空由系统生成，新订单为待调度。',
    parameters: {
      type: 'object',
      properties: {
        customerName: { type: 'string', description: '客户名称，如「宁波化工贸易有限公司」' },
        contactPerson: { type: 'string', description: '联系人' },
        contactPhone: { type: 'string', description: '联系电话' },
        shipAddress: { type: 'string', description: '发货详细地址（省市区可包含在地址里）' },
        recvAddress: { type: 'string', description: '收货详细地址' },
        remark: { type: 'string', description: '备注' },
        items: {
          type: 'array',
          minItems: 1,
          maxItems: 10,
          description: '货品明细',
          items: {
            type: 'object',
            properties: {
              goodsName: { type: 'string', description: '货品名称，如「液碱」' },
              planQty: { type: 'number', description: '计划数量，必须大于 0' },
              unit: { type: 'string', description: '单位，如 吨 / 桶 / 件' },
              packageType: { type: 'string', description: '包装类型，如 槽罐 / 桶装 / 托盘' },
              materialCode: { type: 'string', description: '物料编码（可选）' },
            },
            required: ['goodsName', 'planQty', 'unit'],
            additionalProperties: false,
          },
        },
      },
      required: ['customerName', 'shipAddress', 'recvAddress', 'items'],
      additionalProperties: false,
    },
    handler: async (args) => {
      if (!String(args.customerName || '').trim()) throw new TmsError('客户名称不能为空');
      const items = (args.items || []).map((item) => ({
        goodsName: String(item.goodsName || '').trim(),
        planQty: toNumber(item.planQty),
        unit: item.unit || '吨',
        packageType: item.packageType || '',
        materialCode: item.materialCode || '',
      }));
      if (!items.length) throw new TmsError('至少需要一条货品明细');
      for (const item of items) {
        if (!item.goodsName) throw new TmsError('货品名称不能为空');
        if (!(item.planQty > 0)) throw new TmsError(`货品「${item.goodsName}」的计划数量必须大于 0`);
      }
      const body = {
        sourceType: '0',
        customerName: args.customerName.trim(),
        contactPerson: args.contactPerson || '',
        contactPhone: args.contactPhone || '',
        shipAddress: args.shipAddress,
        recvAddress: args.recvAddress,
        remark: args.remark || '',
        orderDetailList: items,
      };
      const result = await client.admin('/tms/order', { method: 'POST', body });
      let orderId = result.data?.orderId || result.data?.id || null;
      let orderNo = result.data?.orderNo || null;
      if (!orderId) {
        const { rows } = await client.adminRows('/tms/order/list', {
          pageNum: 1,
          pageSize: 5,
          customerName: args.customerName.trim(),
        });
        const latest = rows.sort((a, b) => Number(b.orderId) - Number(a.orderId))[0];
        if (latest) {
          orderId = latest.orderId;
          orderNo = latest.orderNo;
        }
      }
      return { orderId, orderNo, customerName: args.customerName.trim(), items: items.length, status: '0', statusText: '待调度' };
    },
  });

  registry.register({
    name: 'order_update',
    label: '修改订单',
    category: 'dispatch',
    permission: 'write',
    description:
      '修改订单主信息（客户、联系人、电话、发货/收货地址、备注），不改货品明细。只传需要修改的字段；已完全调度的订单请先确认是否允许修改。',
    parameters: {
      type: 'object',
      properties: {
        orderId: { type: 'integer', description: '订单 ID' },
        customerName: { type: 'string', description: '客户名称' },
        contactPerson: { type: 'string', description: '联系人' },
        contactPhone: { type: 'string', description: '联系电话（11 位手机号）' },
        shipAddress: { type: 'string', description: '发货详细地址' },
        recvAddress: { type: 'string', description: '收货详细地址' },
        remark: { type: 'string', description: '备注' },
      },
      required: ['orderId'],
      additionalProperties: false,
    },
    handler: async (args) => {
      const orderId = requireId(args.orderId, 'orderId');
      const fields = ['customerName', 'contactPerson', 'contactPhone', 'shipAddress', 'recvAddress', 'remark'];
      const changes = {};
      for (const key of fields) {
        if (args[key] !== undefined) changes[key] = String(args[key]).trim();
      }
      if (!Object.keys(changes).length) {
        throw new TmsError('至少提供一个要修改的字段（customerName / contactPerson / contactPhone / shipAddress / recvAddress / remark）');
      }
      for (const key of ['customerName', 'shipAddress', 'recvAddress']) {
        if (key in changes && !changes[key]) throw new TmsError(`${key} 不能为空`);
      }
      if (changes.contactPhone && !/^1[3-9]\d{9}$/.test(changes.contactPhone)) {
        throw new TmsError('联系电话格式不正确，应为 11 位手机号');
      }
      const old = await client.adminData(`/tms/order/${orderId}`);
      if (!old) throw new TmsError(`订单 ${orderId} 不存在或已删除`);
      if (String(old.dispatchStatus) === '2') {
        throw new TmsError(`订单 ${old.orderNo} 已完全调度，不能修改主信息`);
      }
      await client.admin('/tms/order', { method: 'PUT', body: { orderId, ...changes } });
      const updated = await client.adminData(`/tms/order/${orderId}`).catch(() => null);
      return {
        orderId,
        orderNo: old.orderNo,
        updatedFields: Object.keys(changes),
        customerName: updated?.customerName ?? changes.customerName ?? old.customerName,
        dispatchStatus: updated?.dispatchStatus ?? old.dispatchStatus,
        statusText: textOf(ORDER_DISPATCH_STATUS, updated?.dispatchStatus ?? old.dispatchStatus),
      };
    },
  });

  registry.register({
    name: 'shipment_create',
    label: '配载建单',
    category: 'dispatch',
    permission: 'write',
    description:
      '把订单明细的剩余量配载给某个承运商，生成一张待提货运单（status=20）。可一次包含同一订单的多条明细。loadQty 不能超过该明细的 remainQty。',
    parameters: {
      type: 'object',
      properties: {
        carrierId: { type: 'integer', description: `承运商 ID（${carriersText}）` },
        items: {
          type: 'array',
          minItems: 1,
          maxItems: 20,
          description: '要配载的订单明细及数量',
          items: {
            type: 'object',
            properties: {
              orderDetailId: { type: 'integer', description: '订单明细 ID（来自 order_get / dispatchable_orders 的 orderDetailId）' },
              loadQty: { type: 'number', description: '本次配载数量，不能超过 remainQty' },
            },
            required: ['orderDetailId', 'loadQty'],
            additionalProperties: false,
          },
        },
        transportType: { type: 'string', enum: ['整车', '零担', '拼车'], description: '运输类型：整车 / 零担 / 拼车，默认 整车' },
        planTotalWeight: { type: 'number', description: '计划总重量（吨，可选）' },
        remark: { type: 'string', description: '备注' },
      },
      required: ['carrierId', 'items'],
      additionalProperties: false,
    },
    handler: async (args, ctx) => {
      const carrierId = requireId(args.carrierId, 'carrierId');
      const carrier = await findCarrier(client, carrierId);
      if (!carrier) throw new TmsError(`承运商 ${carrierId} 不存在`);
      const items = await validateLoadItems(client, args.items);
      const body = {
        carrierId,
        transportType: normalizeTransportType(args.transportType),
        planTotalWeight: args.planTotalWeight ?? undefined,
        remark: args.remark || '',
        items: items.map((item) => ({
          orderDetailId: item.orderDetailId,
          orderId: item.orderId,
          loadQty: item.loadQty,
        })),
      };
      const result = await client.admin('/tms/shipment/createByOrders', { method: 'POST', body });
      const data = result.data || {};
      logger.info?.(`[tms] 配载建单 carrier=${carrierId} shipment=${data.shipmentNo} by ${ctx.sessionId}`);
      return {
        carrierId,
        carrierName: carrier.carrierName,
        shipment: shipmentDetail(data),
        items,
        nextStep: '运单已进入待提货，可继续派车（shipment_assign）或提货确认（shipment_pickup）',
      };
    },
  });

  registry.register({
    name: 'batch_dispatch',
    label: '批量配载',
    category: 'dispatch',
    permission: 'write',
    description:
      '批量为多个待调度订单生成运单：每个订单按其剩余可配载明细，各生成一张运单，全部交给同一个承运商。单次最多 50 个订单。返回逐单结果。',
    parameters: {
      type: 'object',
      properties: {
        orderIds: {
          type: 'array',
          minItems: 1,
          maxItems: 50,
          description: '订单 ID 列表，如 [100, 101]',
          items: { type: 'integer' },
        },
        carrierId: { type: 'integer', description: `承运商 ID（${carriersText}）` },
        transportType: { type: 'string', enum: ['整车', '零担', '拼车'], description: '运输类型，默认 整车' },
        remark: { type: 'string', description: '备注' },
      },
      required: ['orderIds', 'carrierId'],
      additionalProperties: false,
    },
    handler: async (args) => {
      const carrierId = requireId(args.carrierId, 'carrierId');
      const carrier = await findCarrier(client, carrierId);
      if (!carrier) throw new TmsError(`承运商 ${carrierId} 不存在`);
      const ids = [...new Set((args.orderIds || []).map((id) => Number(id)))].filter((id) => Number.isInteger(id) && id > 0);
      if (!ids.length) throw new TmsError('orderIds 不能为空');
      if (ids.length > config.policy.maxBatch) {
        throw new TmsError(`一次最多处理 ${config.policy.maxBatch} 个订单，本次 ${ids.length} 个，请分批执行`);
      }
      const results = [];
      for (const orderId of ids) {
        try {
          const data = await client.adminData(`/tms/order/${orderId}`);
          if (!data) throw new TmsError(`订单 ${orderId} 不存在`);
          const details = (data.orderDetailList || [])
            .map((d) => ({
              ...d,
              remain:
                d.remainQty !== undefined && d.remainQty !== null
                  ? Number(d.remainQty)
                  : Number(d.planQty || 0) - Number(d.dispatchedQty || 0),
            }))
            .filter((d) => d.remain > 0);
          if (!details.length) {
            results.push({ orderId, orderNo: data.orderNo, ok: false, reason: '没有剩余可配载量' });
            continue;
          }
          const body = {
            carrierId,
            transportType: normalizeTransportType(args.transportType),
            remark: args.remark || '',
            items: details.map((d) => ({ orderDetailId: d.detailId, orderId, loadQty: d.remain })),
          };
          const created = await client.admin('/tms/shipment/createByOrders', { method: 'POST', body });
          results.push({
            orderId,
            orderNo: data.orderNo,
            ok: true,
            shipmentId: created.data?.shipmentId,
            shipmentNo: created.data?.shipmentNo,
            loadQty: body.items.reduce((sum, item) => sum + item.loadQty, 0),
          });
        } catch (err) {
          results.push({ orderId, ok: false, reason: err.message });
        }
      }
      const succeeded = results.filter((r) => r.ok).length;
      return {
        carrierId,
        carrierName: carrier.carrierName,
        total: ids.length,
        succeeded,
        failed: ids.length - succeeded,
        results,
      };
    },
  });

  registry.register({
    name: 'shipment_assign',
    label: '派车',
    category: 'carrier',
    permission: 'write',
    description:
      '给待提货运单指派司机与车辆（承运商侧动作，工作台用已配置的承运商账号代执行）。司机与车辆必须属于运单的承运商，运单必须是 20 待提货。',
    parameters: {
      type: 'object',
      properties: {
        shipmentId: { type: 'integer', description: '运单 ID' },
        driverId: { type: 'integer', description: '司机 ID（可用 driver_list 查询）' },
        vehicleId: { type: 'integer', description: '车辆 ID（可用 vehicle_list 查询）' },
      },
      required: ['shipmentId', 'driverId', 'vehicleId'],
      additionalProperties: false,
    },
    handler: async (args) => {
      const shipmentId = requireId(args.shipmentId, 'shipmentId');
      const driverId = requireId(args.driverId, 'driverId');
      const vehicleId = requireId(args.vehicleId, 'vehicleId');
      const detail = await client.adminData(`/tms/shipment/${shipmentId}`);
      const shipment = detail?.shipment || detail;
      if (!shipment) throw new TmsError(`运单 ${shipmentId} 不存在`);
      if (String(shipment.status) !== '20') {
        throw new TmsError(`运单 ${shipment.shipmentNo} 当前状态是「${textOf(SHIPMENT_STATUS, shipment.status)}」，只有待提货的运单可以派车`);
      }
      const [drivers, vehicles] = await Promise.all([
        client.adminRows('/tms/driver/list', { pageNum: 1, pageSize: 100, carrierId: shipment.carrierId }),
        client.adminRows('/tms/vehicle/list', { pageNum: 1, pageSize: 100, carrierId: shipment.carrierId }),
      ]);
      const driver = drivers.rows.find((d) => Number(d.driverId) === driverId);
      const vehicle = vehicles.rows.find((v) => Number(v.vehicleId) === vehicleId);
      if (!driver) throw new TmsError(`司机 ${driverId} 不属于承运商 ${shipment.carrierId}，请用 driver_list 重新选择`);
      if (!vehicle) throw new TmsError(`车辆 ${vehicleId} 不属于承运商 ${shipment.carrierId}，请用 vehicle_list 重新选择`);

      await client.app(shipment.carrierId, '/tms/app/shipment/assign', {
        method: 'POST',
        body: { shipmentId, driverId, vehicleId },
      });
      const updatedVo = await client.adminData(`/tms/shipment/${shipmentId}`).catch(() => null);
      const updated = updatedVo?.shipment || updatedVo;
      return {
        shipmentId,
        shipmentNo: shipment.shipmentNo,
        driver: { driverId, driverName: driver.driverName, phone: driver.phone },
        vehicle: { vehicleId, plateNo: vehicle.plateNo, vehicleType: vehicle.vehicleType },
        status: updated?.status || '20',
        statusText: textOf(SHIPMENT_STATUS, updated?.status || '20'),
      };
    },
  });

  registry.register({
    name: 'shipment_pickup',
    label: '提货确认',
    category: 'carrier',
    permission: 'write',
    description: '提货确认：把待提货运单（20）推进为运输中（30）。承运商侧动作，工作台代执行。',
    parameters: {
      type: 'object',
      properties: {
        shipmentId: { type: 'integer', description: '运单 ID' },
        shipTime: { type: 'string', description: '发货时间，格式 yyyy-MM-dd HH:mm:ss，默认当前时间' },
        companyPodNo: { type: 'string', description: '承运商回单号（可选）' },
      },
      required: ['shipmentId'],
      additionalProperties: false,
    },
    handler: async (args) => {
      const shipmentId = requireId(args.shipmentId, 'shipmentId');
      const detail = await client.adminData(`/tms/shipment/${shipmentId}`);
      const shipment = detail?.shipment || detail;
      if (!shipment) throw new TmsError(`运单 ${shipmentId} 不存在`);
      if (String(shipment.status) !== '20') {
        throw new TmsError(`运单 ${shipment.shipmentNo} 当前是「${textOf(SHIPMENT_STATUS, shipment.status)}」，不能重复提货`);
      }
      await client.app(shipment.carrierId, '/tms/app/shipment/pickup', {
        method: 'POST',
        body: {
          shipmentId,
          shipTime: args.shipTime || formatDateTime(new Date()),
          companyPodNo: args.companyPodNo || '',
        },
      });
      const updatedVo = await client.adminData(`/tms/shipment/${shipmentId}`).catch(() => null);
      const updated = updatedVo?.shipment || updatedVo;
      return {
        shipmentId,
        shipmentNo: shipment.shipmentNo,
        status: updated?.status || '30',
        statusText: textOf(SHIPMENT_STATUS, updated?.status || '30'),
        shipTime: updated?.shipTime || args.shipTime || formatDateTime(new Date()),
      };
    },
  });

  registry.register({
    name: 'pod_batch_audit',
    label: '批量审核回单',
    category: 'review',
    permission: 'write',
    description:
      '批量审核回单（1=通过，2=驳回且必须写 auditRemark），最多 50 条。逐条返回成功或失败，不会因单条失败中止其余条目。',
    parameters: {
      type: 'object',
      properties: {
        items: {
          type: 'array',
          minItems: 1,
          maxItems: 50,
          description: '待审核回单列表',
          items: {
            type: 'object',
            properties: {
              podId: { type: 'integer', description: '回单 ID' },
              auditStatus: { type: 'string', enum: ['1', '2'], description: '1 通过 / 2 驳回' },
              auditRemark: { type: 'string', description: '审核意见，驳回时必填' },
            },
            required: ['podId', 'auditStatus'],
            additionalProperties: false,
          },
        },
      },
      required: ['items'],
      additionalProperties: false,
    },
    handler: async (args) => {
      const items = Array.isArray(args.items) ? args.items : [];
      const limit = Math.min(50, config.policy?.maxBatch || 50);
      if (!items.length) throw new TmsError('items 不能为空');
      if (items.length > limit) throw new TmsError(`一次最多审核 ${limit} 条回单，本次 ${items.length} 条`);
      const results = [];
      for (const raw of items) {
        const podId = Number(raw.podId);
        const auditStatus = String(raw.auditStatus ?? '');
        try {
          if (!Number.isInteger(podId) || podId <= 0) throw new TmsError('podId 必须是正整数');
          if (!['1', '2'].includes(auditStatus)) throw new TmsError('auditStatus 只能是 1 或 2');
          if (auditStatus === '2' && !String(raw.auditRemark || '').trim()) {
            throw new TmsError('驳回必须填写审核意见');
          }
          const pod = await client.adminData(`/tms/pod/${podId}`);
          if (!pod) throw new TmsError('回单不存在');
          if (String(pod.auditStatus) !== '0') {
            throw new TmsError(`当前是「${textOf(POD_AUDIT_STATUS, pod.auditStatus)}」，不能重复审核`);
          }
          await client.admin('/tms/pod/audit', {
            method: 'POST',
            body: { podId, auditStatus, auditRemark: raw.auditRemark || '' },
          });
          results.push({ podId, ok: true, auditStatus, statusText: textOf(POD_AUDIT_STATUS, auditStatus) });
        } catch (error) {
          results.push({ podId: Number.isFinite(podId) ? podId : raw.podId, ok: false, error: error?.message || String(error) });
        }
      }
      const success = results.filter((r) => r.ok).length;
      return { total: results.length, success, failed: results.length - success, results };
    },
  });

  registry.register({
    name: 'pod_audit',
    label: '回单审核',
    category: 'review',
    permission: 'write',
    description:
      '审核回单：auditStatus=1 通过（运单变为 40 已签收），auditStatus=2 驳回（必须填写 auditRemark）。只能审核待审核（0）的回单。',
    parameters: {
      type: 'object',
      properties: {
        podId: { type: 'integer', description: '回单 ID（pod_list 的 podId）' },
        auditStatus: { type: 'string', enum: ['1', '2'], description: '1 通过 / 2 驳回' },
        auditRemark: { type: 'string', description: '审核意见，驳回时必填' },
      },
      required: ['podId', 'auditStatus'],
      additionalProperties: false,
    },
    handler: async (args) => {
      const podId = requireId(args.podId, 'podId');
      const auditStatus = String(args.auditStatus);
      if (!['1', '2'].includes(auditStatus)) throw new TmsError('auditStatus 只能是 1（通过）或 2（驳回）');
      if (auditStatus === '2' && !String(args.auditRemark || '').trim()) {
        throw new TmsError('驳回必须填写审核意见（auditRemark）');
      }
      const pod = await client.adminData(`/tms/pod/${podId}`);
      if (!pod) throw new TmsError(`回单 ${podId} 不存在`);
      if (String(pod.auditStatus) !== '0') {
        throw new TmsError(`回单 ${podId} 当前是「${textOf(POD_AUDIT_STATUS, pod.auditStatus)}」，不能重复审核`);
      }
      await client.admin('/tms/pod/audit', {
        method: 'POST',
        body: { podId, auditStatus, auditRemark: args.auditRemark || '' },
      });
      const updated = await client.adminData(`/tms/pod/${podId}`).catch(() => null);
      return {
        podId,
        shipmentId: pod.shipmentId,
        shipmentNo: pod.shipmentNo,
        auditStatus,
        statusText: textOf(POD_AUDIT_STATUS, auditStatus),
        auditRemark: args.auditRemark || '',
        shipmentStatus: updated?.shipmentStatus || (auditStatus === '1' ? '40' : undefined),
        shipmentStatusText: textOf(SHIPMENT_STATUS, updated?.shipmentStatus || (auditStatus === '1' ? '40' : '')),
      };
    },
  });

  registry.register({
    name: 'ops_daily_report',
    label: '运营日报',
    category: 'query',
    permission: 'read',
    description:
      '汇总今日运营概况：订单/运单状态分布、今日新增订单、待审核回单、待提货与在途运单，并给出需要关注的异常清单。',
    parameters: { type: 'object', properties: {}, additionalProperties: false },
    handler: async () => {
      const statusCount = (path, field, statuses) => Promise.all(
        statuses.map((status) => client.adminRows(path, { pageNum: 1, pageSize: 1, [field]: status })),
      );
      const now = new Date();
      const today = formatDateTime(now).slice(0, 10);
      const [orderStatus, shipmentStatus, podStatus, newToday] = await Promise.all([
        statusCount('/tms/order/list', 'dispatchStatus', Object.keys(ORDER_DISPATCH_STATUS)),
        statusCount('/tms/shipment/list', 'status', Object.keys(SHIPMENT_STATUS)),
        statusCount('/tms/pod/list', 'auditStatus', Object.keys(POD_AUDIT_STATUS)),
        client.adminRows('/tms/order/list', { pageNum: 1, pageSize: 1, 'params[beginTime]': today, 'params[endTime]': today }),
      ]);
      const toList = (statuses, results, dict) => statuses
        .map((status, i) => ({ status, count: results[i].total, statusText: textOf(dict, status) }))
        .filter((item) => item.count > 0);
      const orderBy = toList(Object.keys(ORDER_DISPATCH_STATUS), orderStatus, ORDER_DISPATCH_STATUS);
      const shipmentBy = toList(Object.keys(SHIPMENT_STATUS), shipmentStatus, SHIPMENT_STATUS);
      const shipCount = (status) => shipmentStatus[Object.keys(SHIPMENT_STATUS).indexOf(status)]?.total || 0;
      const pendingPods = podStatus[Object.keys(POD_AUDIT_STATUS).indexOf('0')]?.total || 0;
      const attention = [];
      if (pendingPods) attention.push({ level: 'warn', type: 'pod_pending', text: `${pendingPods} 条回单待审核` });
      if (shipCount('20')) attention.push({ level: 'info', type: 'pickup_pending', text: `${shipCount('20')} 张运单待提货` });
      if (shipCount('30')) attention.push({ level: 'info', type: 'in_transit', text: `${shipCount('30')} 张运单在途` });
      return {
        generatedAt: formatDateTime(now),
        date: today,
        orders: { total: orderStatus.reduce((sum, item) => sum + item.total, 0), byStatus: orderBy, newToday: newToday.total },
        shipments: { total: shipmentStatus.reduce((sum, item) => sum + item.total, 0), byStatus: shipmentBy, waitingPickup: shipCount('20'), inTransit: shipCount('30') },
        pods: { total: podStatus.reduce((sum, item) => sum + item.total, 0), pendingAudit: pendingPods },
        attention,
      };
    },
  });

  /* ------------------------------------------------------------------ 全域能力补齐 */

  registry.register({
    name: 'order_update_details',
    label: '调整订单明细',
    category: 'dispatch',
    permission: 'write',
    description:
      '整单替换订单的货品明细。必须提交该订单的完整明细清单：保留的旧明细必须带 detailId，新增的不带；未提交的明细会被删除。已配载的明细不能删除，计划数量也不能小于已配载数量。',
    parameters: {
      type: 'object',
      properties: {
        orderId: { type: 'integer', description: '订单 ID' },
        items: {
          type: 'array',
          minItems: 1,
          maxItems: 50,
          items: {
            type: 'object',
            properties: {
              detailId: { type: 'integer', description: '原有明细 ID（来自 order_get；新增明细不传）' },
              goodsName: { type: 'string', description: '货品名称' },
              planQty: { type: 'number', description: '计划数量，必须大于 0' },
              unit: { type: 'string', description: '单位' },
              packageType: { type: 'string', description: '包装类型（必填）' },
              materialCode: { type: 'string', description: '物料编码（可选）' },
            },
            required: ['goodsName', 'planQty', 'unit', 'packageType'],
            additionalProperties: false,
          },
        },
      },
      required: ['orderId', 'items'],
      additionalProperties: false,
    },
    handler: async (args) => {
      const orderId = requireId(args.orderId, 'orderId');
      if (!Array.isArray(args.items) || !args.items.length) throw new TmsError('items 不能为空');
      const old = await client.adminData(`/tms/order/${orderId}`);
      if (!old) throw new TmsError(`订单 ${orderId} 不存在或已删除`);
      const oldDetails = Array.isArray(old.orderDetailList) ? old.orderDetailList : [];
      const oldById = new Map(oldDetails.map((d) => [Number(d.detailId), d]));
      const items = args.items.map((raw) => {
        const detailId = raw.detailId === undefined || raw.detailId === null ? null : requireId(raw.detailId, 'detailId');
        const item = {
          detailId,
          goodsName: String(raw.goodsName || '').trim(),
          planQty: toNumber(raw.planQty),
          unit: String(raw.unit || '').trim(),
          packageType: String(raw.packageType || '').trim(),
          materialCode: raw.materialCode === undefined ? '' : String(raw.materialCode).trim(),
        };
        if (!item.goodsName) throw new TmsError('每条明细的 goodsName 不能为空');
        if (!(item.planQty > 0)) throw new TmsError(`货品「${item.goodsName}」的计划数量必须大于 0`);
        if (!item.unit) throw new TmsError(`货品「${item.goodsName}」的单位不能为空`);
        if (!item.packageType) throw new TmsError(`货品「${item.goodsName}」的包装类型不能为空`);
        if (detailId !== null && !oldById.has(detailId)) throw new TmsError(`明细 ${detailId} 不属于订单 ${orderId}`);
        return item;
      });
      const submittedIds = new Set(items.filter((i) => i.detailId !== null).map((i) => i.detailId));
      for (const oldDetail of oldDetails) {
        const dispatched = Number(oldDetail.dispatchedQty || 0);
        if (dispatched > 0 && !submittedIds.has(Number(oldDetail.detailId))) {
          throw new TmsError(`货品「${oldDetail.goodsName}」已产生配载 ${dispatched}，不能删除该明细`);
        }
        if (submittedIds.has(Number(oldDetail.detailId))) {
          const next = items.find((i) => i.detailId === Number(oldDetail.detailId));
          if (Number(next.planQty) < dispatched) {
            throw new TmsError(`货品「${oldDetail.goodsName}」的计划数量不能小于已配载数量 ${dispatched}`);
          }
        }
      }
      const body = {
        orderId,
        orderDetailList: items.map((item) => {
          const row = {
            goodsName: item.goodsName,
            planQty: item.planQty,
            unit: item.unit,
            packageType: item.packageType,
            materialCode: item.materialCode,
          };
          if (item.detailId !== null) row.detailId = item.detailId;
          return row;
        }),
      };
      await client.admin('/tms/order', { method: 'PUT', body });
      const updated = await client.adminData(`/tms/order/${orderId}`).catch(() => null);
      return {
        orderId,
        orderNo: old.orderNo,
        detailCount: (updated?.orderDetailList || []).length,
        details: (updated?.orderDetailList || []).map(detailBrief),
      };
    },
  });

  registry.register({
    name: 'order_delete',
    label: '删除订单',
    category: 'dispatch',
    permission: 'write',
    description: '删除一个订单（同时删除其货品明细）。只有从未产生配载记录的订单可以删除；有配载记录的请先删除相关待提货运单。',
    parameters: {
      type: 'object',
      properties: { orderId: { type: 'integer', description: '订单 ID' } },
      required: ['orderId'],
      additionalProperties: false,
    },
    handler: async (args) => {
      const orderId = requireId(args.orderId, 'orderId');
      const old = await client.adminData(`/tms/order/${orderId}`);
      if (!old) throw new TmsError(`订单 ${orderId} 不存在或已删除`);
      const oldDetails = Array.isArray(old.orderDetailList) ? old.orderDetailList : [];
      if (oldDetails.some((d) => Number(d.dispatchedQty || 0) > 0)) {
        throw new TmsError(`订单 ${old.orderNo} 已存在配载记录，不允许删除，请先删除相关运单`);
      }
      await client.admin(`/tms/order/${orderId}`, { method: 'DELETE' });
      return { orderId, orderNo: old.orderNo, deleted: true };
    },
  });

  registry.register({
    name: 'order_parse_address',
    label: '地址解析',
    category: 'query',
    permission: 'read',
    description:
      '把一段中文地址智能拆分为省、市、区、详细地址。新建订单前可用它核对 shipAddress/recvAddress 的拆分结果。',
    parameters: {
      type: 'object',
      properties: { address: { type: 'string', description: '完整地址文本' } },
      required: ['address'],
      additionalProperties: false,
    },
    handler: async (args) => {
      const address = String(args.address || '').trim();
      if (!address) throw new TmsError('address 不能为空');
      const result = await client.admin('/tms/order/parseAddress', { query: { address } });
      const data = result.data && typeof result.data === 'object' ? result.data : result;
      return {
        address,
        province: data.province || '',
        city: data.city || '',
        district: data.district || '',
        detail: data.detail || '',
      };
    },
  });

  registry.register({
    name: 'order_calculate_distance',
    label: '运输距离测算',
    category: 'query',
    permission: 'read',
    description: '根据发货地址和收货地址估算运输距离（公里）。用于新建订单前预估运距。',
    parameters: {
      type: 'object',
      properties: {
        shipAddress: { type: 'string', description: '发货地址' },
        recvAddress: { type: 'string', description: '收货地址' },
      },
      required: ['shipAddress', 'recvAddress'],
      additionalProperties: false,
    },
    handler: async (args) => {
      const shipAddress = String(args.shipAddress || '').trim();
      const recvAddress = String(args.recvAddress || '').trim();
      if (!shipAddress || !recvAddress) throw new TmsError('shipAddress 和 recvAddress 不能为空');
      const r = await client.admin('/tms/order/calculateDistance', { query: { shipAddress, recvAddress } });
      const d = r.data && typeof r.data === 'object' ? r.data : r;
      return {
        shipAddress,
        recvAddress,
        distanceKm: d.distanceKm ?? 0,
        estimated: Boolean(d.estimated),
        message: d.message || (d.estimated ? '已按城市估算' : '无法识别城市，请手工填写运输距离'),
      };
    },
  });

  registry.register({
    name: 'shipment_update',
    label: '修改运单',
    category: 'dispatch',
    permission: 'write',
    description: '修改待提货运单（20）的基础信息，只允许改运输类型、计划总重量和备注；已提货运单不能改。',
    parameters: {
      type: 'object',
      properties: {
        shipmentId: { type: 'integer', description: '运单 ID' },
        transportType: { type: 'string', enum: ['整车', '零担', '拼车'], description: '整车 / 零担 / 拼车' },
        planTotalWeight: { type: 'number', description: '计划总重量（吨）' },
        remark: { type: 'string', description: '备注' },
      },
      required: ['shipmentId'],
      additionalProperties: false,
    },
    handler: async (args) => {
      const shipmentId = requireId(args.shipmentId, 'shipmentId');
      const detail = await client.adminData(`/tms/shipment/${shipmentId}`);
      const shipment = detail?.shipment || detail;
      if (!shipment) throw new TmsError(`运单 ${shipmentId} 不存在`);
      if (String(shipment.status) !== '20') {
        throw new TmsError(`运单 ${shipment.shipmentNo} 当前是「${textOf(SHIPMENT_STATUS, shipment.status)}」，只有待提货的运单可以修改`);
      }
      const changes = {};
      if (args.transportType !== undefined) {
        changes.transportType = normalizeTransportType(args.transportType);
      }
      if (args.planTotalWeight !== undefined) {
        const n = toNumber(args.planTotalWeight);
        if (n === null || n < 0) throw new TmsError('planTotalWeight 不能小于 0');
        changes.planTotalWeight = n;
      }
      if (args.remark !== undefined) changes.remark = String(args.remark);
      if (!Object.keys(changes).length) throw new TmsError('至少提供一个要修改的字段（transportType / planTotalWeight / remark）');
      await client.admin('/tms/shipment', { method: 'PUT', body: { shipmentId, ...changes } });
      const updatedVo = await client.adminData(`/tms/shipment/${shipmentId}`).catch(() => null);
      const updated = updatedVo?.shipment || updatedVo;
      return { shipmentId, shipmentNo: shipment.shipmentNo, updatedFields: Object.keys(changes), transportType: updated?.transportType ?? shipment.transportType, planTotalWeight: updated?.planTotalWeight ?? shipment.planTotalWeight, remark: updated?.remark ?? shipment.remark, status: '20', statusText: textOf(SHIPMENT_STATUS, '20') };
    },
  });

  registry.register({
    name: 'shipment_delete',
    label: '删除运单',
    category: 'dispatch',
    permission: 'write',
    description: '删除一张待提货运单（20），仅限尚未录入司机/车辆的运单。删除后会回退对应订单明细的已配载数量并刷新订单调度状态。',
    parameters: {
      type: 'object',
      properties: { shipmentId: { type: 'integer', description: '运单 ID' } },
      required: ['shipmentId'],
      additionalProperties: false,
    },
    handler: async (args) => {
      const shipmentId = requireId(args.shipmentId, 'shipmentId');
      const detail = await client.adminData(`/tms/shipment/${shipmentId}`);
      const shipment = detail?.shipment || detail;
      if (!shipment) throw new TmsError(`运单 ${shipmentId} 不存在或已删除`);
      if (String(shipment.status) !== '20') {
        throw new TmsError(`运单 ${shipment.shipmentNo} 已提货，不允许删除`);
      }
      if (shipment.driverId !== null && shipment.driverId !== undefined) {
        throw new TmsError(`运单 ${shipment.shipmentNo} 已录入派车信息，不允许删除`);
      }
      const loadList = Array.isArray(detail?.loadList) ? detail.loadList : [];
      const restoredLoadQty = loadList.reduce((sum, l) => sum + Number(l.loadQty || 0), 0);
      await client.admin(`/tms/shipment/${shipmentId}`, { method: 'DELETE' });
      return { shipmentId, shipmentNo: shipment.shipmentNo, deleted: true, restoredLoadQty };
    },
  });

  registry.register({
    name: 'shipment_accept',
    label: '承运商接单',
    category: 'carrier',
    permission: 'write',
    description: '承运商侧接单（工作台代执行）。当前系统建单后直接是 20 待提货，因此 20/30/40 状态接单是幂等空操作。',
    parameters: {
      type: 'object',
      properties: { shipmentId: { type: 'integer', description: '运单 ID' } },
      required: ['shipmentId'],
      additionalProperties: false,
    },
    handler: async (args) => {
      const shipmentId = requireId(args.shipmentId, 'shipmentId');
      const detail = await client.adminData(`/tms/shipment/${shipmentId}`);
      const shipment = detail?.shipment || detail;
      if (!shipment) throw new TmsError(`运单 ${shipmentId} 不存在或已删除`);
      if (!['10', '20', '30', '40'].includes(String(shipment.status))) {
        throw new TmsError(`运单 ${shipment.shipmentNo} 当前状态不支持接单`);
      }
      await client.app(shipment.carrierId, '/tms/app/shipment/accept', { method: 'POST', body: { shipmentId } });
      const updatedVo = await client.adminData(`/tms/shipment/${shipmentId}`).catch(() => null);
      const updated = updatedVo?.shipment || updatedVo;
      return { shipmentId, shipmentNo: shipment.shipmentNo, status: updated?.status || shipment.status, statusText: textOf(SHIPMENT_STATUS, updated?.status || shipment.status), note: String(shipment.status) === '10' ? '已接单' : '当前状态无需接单（幂等成功）' };
    },
  });

  registry.register({
    name: 'pod_submit',
    label: '提交回单',
    category: 'carrier',
    permission: 'write',
    description:
      '承运商侧提交回单（工作台代执行）。仅运输中（30）的运单可提交，需要签收数量 signQty、签收单照片 signPhoto、复磅单照片 reweightPhoto（/profile/upload/ 下的真实图片 URL）。待审核/已通过的不能重复提交；驳回的可用同一运单再次提交。',
    parameters: {
      type: 'object',
      properties: {
        shipmentId: { type: 'integer', description: '运单 ID' },
        signQty: { type: 'number', description: '签收数量，必须大于 0 且不超过计划总量' },
        signPhoto: { type: 'string', description: '签收单照片 URL' },
        reweightPhoto: { type: 'string', description: '复磅单照片 URL' },
        companyPodNo: { type: 'string', description: '承运商回单号（可选）' },
        remark: { type: 'string', description: '备注' },
        reuseFromPodId: { type: 'integer', description: '驳回重提时可复用该回单的两张照片 URL' },
      },
      required: ['shipmentId'],
      additionalProperties: false,
    },
    handler: async (args) => {
      const shipmentId = requireId(args.shipmentId, 'shipmentId');
      const detail = await client.adminData(`/tms/shipment/${shipmentId}`);
      const shipment = detail?.shipment || detail;
      if (!shipment) throw new TmsError(`运单 ${shipmentId} 不存在或已删除`);
      if (String(shipment.status) !== '30') {
        throw new TmsError(`运单 ${shipment.shipmentNo} 当前是「${textOf(SHIPMENT_STATUS, shipment.status)}」，只有运输中的运单可以提交回单`);
      }
      const { rows } = await client.adminRows('/tms/pod/list', { pageNum: 1, pageSize: 50, shipmentId });
      const current = rows.find((p) => Number(p.shipmentId) === shipmentId) || null;
      if (current && String(current.auditStatus) !== '2') {
        throw new TmsError(`该运单回单当前是「${textOf(POD_AUDIT_STATUS, current.auditStatus)}」，不能重复提交`);
      }
      let reuse = null;
      if (args.reuseFromPodId !== undefined) {
        reuse = await client.adminData(`/tms/pod/${requireId(args.reuseFromPodId, 'reuseFromPodId')}`);
        if (!reuse) throw new TmsError(`回单 ${args.reuseFromPodId} 不存在`);
        if (Number(reuse.shipmentId) !== shipmentId) throw new TmsError('reuseFromPodId 不属于该运单');
      }
      const signPhoto = String(args.signPhoto || reuse?.signPhoto || current?.signPhoto || '').trim();
      const reweightPhoto = String(args.reweightPhoto || reuse?.reweightPhoto || current?.reweightPhoto || '').trim();
      if (!signPhoto || !reweightPhoto) throw new TmsError('必须提供 signPhoto 和 reweightPhoto 两个照片 URL');
      let signQty = toNumber(args.signQty);
      if (signQty === null && current) signQty = toNumber(current.signQty);
      if (!(signQty > 0)) throw new TmsError('signQty 必须大于 0');
      if (shipment.planShipQty !== null && signQty > Number(shipment.planShipQty)) {
        throw new TmsError(`签收数量不能大于计划总量 ${shipment.planShipQty}`);
      }
      const body = {
        shipmentId,
        signQty,
        signPhoto,
        reweightPhoto,
        companyPodNo: args.companyPodNo !== undefined ? String(args.companyPodNo) : current?.companyPodNo || '',
        remark: args.remark !== undefined ? String(args.remark) : current?.remark || '',
      };
      await client.app(shipment.carrierId, '/tms/app/shipment/podByUrl', { method: 'POST', body });
      const fresh = await client.adminRows('/tms/pod/list', { pageNum: 1, pageSize: 50, shipmentId });
      const pod = fresh.rows.find((p) => Number(p.shipmentId) === shipmentId) || null;
      return { shipmentId, shipmentNo: shipment.shipmentNo, podId: pod?.podId || current?.podId || null, signQty, auditStatus: '0', statusText: textOf(POD_AUDIT_STATUS, '0') };
    },
  });

  /* ---------------------------- 基础资料：承运商 ---------------------------- */

  registry.register({
    name: 'carrier_get',
    label: '承运商详情',
    category: 'query',
    permission: 'read',
    description: '查询单个承运商的完整资料（联系人、合同、结算、登录账号等；密码永不返回）。',
    parameters: { type: 'object', properties: { carrierId: { type: 'integer' } }, required: ['carrierId'], additionalProperties: false },
    handler: async (args) => {
      const carrierId = requireId(args.carrierId, 'carrierId');
      const data = await client.adminData(`/tms/carrier/${carrierId}`);
      if (!data) throw new TmsError(`承运商 ${carrierId} 不存在`);
      delete data.password;
      return data;
    },
  });

  registry.register({
    name: 'carrier_create',
    label: '新增承运商',
    category: 'masterdata',
    permission: 'write',
    description: '新增承运商。carrierName、carrierCode、loginName、password 必填；carrierCode 与 loginName 全系统唯一。',
    parameters: {
      type: 'object',
      properties: {
        carrierName: { type: 'string' }, carrierCode: { type: 'string' }, loginName: { type: 'string' }, password: { type: 'string' },
        contactPerson: { type: 'string' }, contactPhone: { type: 'string' }, email: { type: 'string' }, address: { type: 'string' },
        licenseNo: { type: 'string' }, licenseFile: { type: 'string' }, contractStart: { type: 'string', description: 'yyyy-MM-dd' },
        contractEnd: { type: 'string', description: 'yyyy-MM-dd' }, settleType: { type: 'string' }, taxRate: { type: 'number' },
        invoiceType: { type: 'string' }, status: { type: 'string', enum: ['0', '1'], description: '0 正常 / 1 停用' }, remark: { type: 'string' },
      },
      required: ['carrierName', 'carrierCode', 'loginName', 'password'],
      additionalProperties: false,
    },
    handler: async (args) => {
      const body = {
        carrierName: String(args.carrierName || '').trim(), carrierCode: String(args.carrierCode || '').trim(),
        loginName: String(args.loginName || '').trim(), password: String(args.password || ''),
      };
      if (!body.carrierName || !body.carrierCode || !body.loginName || !body.password) throw new TmsError('carrierName / carrierCode / loginName / password 均为必填');
      for (const key of ['contactPerson', 'contactPhone', 'email', 'address', 'licenseNo', 'licenseFile', 'contractStart', 'contractEnd', 'settleType', 'invoiceType', 'status', 'remark']) if (args[key] !== undefined) body[key] = String(args[key]).trim();
      if (args.taxRate !== undefined) body.taxRate = toNumber(args.taxRate);
      await client.admin('/tms/carrier', { method: 'POST', body });
      const { rows } = await client.adminRows('/tms/carrier/list', { pageNum: 1, pageSize: 100 });
      const created = rows.filter((r) => r.carrierCode === body.carrierCode).sort((a, b) => Number(b.carrierId) - Number(a.carrierId))[0];
      return { created: true, carrierId: created?.carrierId ?? null, carrierName: body.carrierName, carrierCode: body.carrierCode, loginName: body.loginName };
    },
  });

  registry.register({
    name: 'carrier_update',
    label: '修改承运商',
    category: 'masterdata',
    permission: 'write',
    description: '修改承运商资料，只传要改的字段；password 非空表示重置登录密码，留空不改。修改后该承运商已登录令牌会失效。',
    parameters: {
      type: 'object',
      properties: { carrierId: { type: 'integer' }, carrierName: { type: 'string' }, carrierCode: { type: 'string' }, loginName: { type: 'string' }, password: { type: 'string' }, contactPerson: { type: 'string' }, contactPhone: { type: 'string' }, email: { type: 'string' }, address: { type: 'string' }, licenseNo: { type: 'string' }, licenseFile: { type: 'string' }, contractStart: { type: 'string' }, contractEnd: { type: 'string' }, settleType: { type: 'string' }, taxRate: { type: 'number' }, invoiceType: { type: 'string' }, status: { type: 'string', enum: ['0', '1'] }, remark: { type: 'string' } },
      required: ['carrierId'],
      additionalProperties: false,
    },
    handler: async (args) => {
      const carrierId = requireId(args.carrierId, 'carrierId');
      const old = await client.adminData(`/tms/carrier/${carrierId}`);
      if (!old) throw new TmsError(`承运商 ${carrierId} 不存在`);
      const keys = ['carrierName', 'carrierCode', 'contactPerson', 'contactPhone', 'email', 'address', 'licenseNo', 'licenseFile', 'contractStart', 'contractEnd', 'settleType', 'taxRate', 'invoiceType', 'loginName', 'status', 'remark'];
      const body = { carrierId };
      for (const key of keys) if (old[key] !== undefined && old[key] !== null) body[key] = old[key];
      for (const key of keys) if (args[key] !== undefined) body[key] = key === 'taxRate' ? toNumber(args[key]) : String(args[key]).trim();
      if (args.password !== undefined && String(args.password) !== '') body.password = String(args.password);
      await client.admin('/tms/carrier', { method: 'PUT', body });
      const updated = await client.adminData(`/tms/carrier/${carrierId}`).catch(() => null);
      delete updated?.password;
      return { carrierId, updated: true, carrierName: updated?.carrierName || body.carrierName, carrierCode: updated?.carrierCode || body.carrierCode, status: updated?.status || body.status };
    },
  });

  registry.register({
    name: 'carrier_delete',
    label: '删除承运商',
    category: 'masterdata',
    permission: 'write',
    description: '删除承运商。只有没有运单、司机、车辆的空档案才可删除；否则请改为停用（carrier_update status=1）。',
    parameters: { type: 'object', properties: { carrierId: { type: 'integer' } }, required: ['carrierId'], additionalProperties: false },
    handler: async (args) => {
      const carrierId = requireId(args.carrierId, 'carrierId');
      const old = await client.adminData(`/tms/carrier/${carrierId}`);
      if (!old) throw new TmsError(`承运商 ${carrierId} 不存在`);
      await client.admin(`/tms/carrier/${carrierId}`, { method: 'DELETE' });
      return { carrierId, carrierName: old.carrierName, deleted: true };
    },
  });

  /* ---------------------------- 基础资料：司机 ---------------------------- */

  registry.register({
    name: 'driver_get',
    label: '司机详情',
    category: 'query',
    permission: 'read',
    description: '查询单个司机的完整档案（身份证、驾驶证、默认车辆等）。',
    parameters: { type: 'object', properties: { driverId: { type: 'integer' } }, required: ['driverId'], additionalProperties: false },
    handler: async (args) => {
      const driverId = requireId(args.driverId, 'driverId');
      const data = await client.adminData(`/tms/driver/${driverId}`);
      if (!data) throw new TmsError(`司机 ${driverId} 不存在`);
      return data;
    },
  });

  registry.register({
    name: 'driver_create',
    label: '新增司机',
    category: 'masterdata',
    permission: 'write',
    description: '新增司机档案。carrierId、driverName、phone、idCard（18 位）、licenseNo、licenseType（A1/A2/B2/C1）必填。',
    parameters: {
      type: 'object',
      properties: { carrierId: { type: 'integer' }, driverName: { type: 'string' }, phone: { type: 'string' }, idCard: { type: 'string' }, licenseNo: { type: 'string' }, licenseType: { type: 'string', enum: ['A1', 'A2', 'B2', 'C1'] }, idCardImg: { type: 'string' }, licenseImg: { type: 'string' }, licenseExpire: { type: 'string', description: 'yyyy-MM-dd' }, defaultVehicleId: { type: 'integer' }, status: { type: 'string', enum: ['0', '1'] }, remark: { type: 'string' } },
      required: ['carrierId', 'driverName', 'phone', 'idCard', 'licenseNo', 'licenseType'],
      additionalProperties: false,
    },
    handler: async (args) => {
      const body = { carrierId: requireId(args.carrierId, 'carrierId'), driverName: String(args.driverName || '').trim(), phone: String(args.phone || '').trim(), idCard: String(args.idCard || '').trim().toUpperCase(), licenseNo: String(args.licenseNo || '').trim(), licenseType: String(args.licenseType || '') };
      if (!body.driverName || !body.phone || !body.idCard || !body.licenseNo || !body.licenseType) throw new TmsError('carrierId / driverName / phone / idCard / licenseNo / licenseType 均为必填');
      for (const key of ['idCardImg', 'licenseImg', 'licenseExpire', 'status', 'remark']) if (args[key] !== undefined) body[key] = String(args[key]).trim();
      if (args.defaultVehicleId !== undefined) body.defaultVehicleId = requireId(args.defaultVehicleId, 'defaultVehicleId');
      await client.admin('/tms/driver', { method: 'POST', body });
      const { rows } = await client.adminRows('/tms/driver/list', { pageNum: 1, pageSize: 100 });
      const created = rows.filter((r) => r.phone === body.phone).sort((a, b) => Number(b.driverId) - Number(a.driverId))[0];
      return { created: true, driverId: created?.driverId ?? null, driverName: body.driverName, phone: body.phone, carrierId: body.carrierId };
    },
  });

  registry.register({
    name: 'driver_update',
    label: '修改司机',
    category: 'masterdata',
    permission: 'write',
    description: '修改司机档案，只传要改的字段。不能更换所属承运商；defaultVehicleId 必须属于同一承运商；status 可改 0 正常/1 停用。',
    parameters: {
      type: 'object',
      properties: { driverId: { type: 'integer' }, driverName: { type: 'string' }, phone: { type: 'string' }, idCard: { type: 'string' }, licenseNo: { type: 'string' }, licenseType: { type: 'string', enum: ['A1', 'A2', 'B2', 'C1'] }, idCardImg: { type: 'string' }, licenseImg: { type: 'string' }, licenseExpire: { type: 'string' }, defaultVehicleId: { type: 'integer' }, status: { type: 'string', enum: ['0', '1'] }, remark: { type: 'string' } },
      required: ['driverId'],
      additionalProperties: false,
    },
    handler: async (args) => {
      const driverId = requireId(args.driverId, 'driverId');
      const old = await client.adminData(`/tms/driver/${driverId}`);
      if (!old) throw new TmsError(`司机 ${driverId} 不存在`);
      const keys = ['driverName', 'phone', 'idCard', 'idCardImg', 'licenseNo', 'licenseImg', 'licenseType', 'licenseExpire', 'defaultVehicleId', 'status', 'remark'];
      const body = { driverId, carrierId: old.carrierId };
      for (const key of keys) if (old[key] !== undefined && old[key] !== null) body[key] = old[key];
      for (const key of keys) if (args[key] !== undefined) body[key] = key === 'defaultVehicleId' ? Number(args[key]) : String(args[key]).trim();
      if (body.idCard) body.idCard = String(body.idCard).toUpperCase();
      await client.admin('/tms/driver', { method: 'PUT', body });
      const updated = await client.adminData(`/tms/driver/${driverId}`).catch(() => null);
      return { driverId, updated: true, driverName: updated?.driverName || body.driverName, phone: updated?.phone || body.phone, status: updated?.status || body.status };
    },
  });

  registry.register({
    name: 'driver_delete',
    label: '删除司机',
    category: 'masterdata',
    permission: 'write',
    description: '删除司机档案。存在待提货（20）运单的司机会被拒绝；删除时会自动解除其默认车辆绑定。',
    parameters: { type: 'object', properties: { driverId: { type: 'integer' } }, required: ['driverId'], additionalProperties: false },
    handler: async (args) => {
      const driverId = requireId(args.driverId, 'driverId');
      const old = await client.adminData(`/tms/driver/${driverId}`);
      if (!old) throw new TmsError(`司机 ${driverId} 不存在`);
      await client.admin(`/tms/driver/${driverId}`, { method: 'DELETE' });
      return { driverId, driverName: old.driverName, deleted: true };
    },
  });

  /* ---------------------------- 基础资料：车辆 ---------------------------- */

  registry.register({
    name: 'vehicle_get',
    label: '车辆详情',
    category: 'query',
    permission: 'read',
    description: '查询单个车辆的完整档案。',
    parameters: { type: 'object', properties: { vehicleId: { type: 'integer' } }, required: ['vehicleId'], additionalProperties: false },
    handler: async (args) => {
      const vehicleId = requireId(args.vehicleId, 'vehicleId');
      const data = await client.adminData(`/tms/vehicle/${vehicleId}`);
      if (!data) throw new TmsError(`车辆 ${vehicleId} 不存在`);
      return data;
    },
  });

  registry.register({
    name: 'vehicle_create',
    label: '新增车辆',
    category: 'masterdata',
    permission: 'write',
    description: '新增车辆档案。carrierId、plateNo、vehicleType、loadTon（>0）必填，车牌号全系统唯一。',
    parameters: {
      type: 'object',
      properties: { carrierId: { type: 'integer' }, plateNo: { type: 'string' }, plateType: { type: 'string' }, vehicleType: { type: 'string' }, loadTon: { type: 'number' }, lengthM: { type: 'number' }, ownerName: { type: 'string' }, roadTransportNo: { type: 'string' }, insuranceExpire: { type: 'string', description: 'yyyy-MM-dd' }, status: { type: 'string', enum: ['0', '1'] }, remark: { type: 'string' } },
      required: ['carrierId', 'plateNo', 'vehicleType', 'loadTon'],
      additionalProperties: false,
    },
    handler: async (args) => {
      const body = { carrierId: requireId(args.carrierId, 'carrierId'), plateNo: String(args.plateNo || '').trim().toUpperCase(), vehicleType: String(args.vehicleType || '').trim(), loadTon: toNumber(args.loadTon) };
      if (!body.plateNo || !body.vehicleType) throw new TmsError('plateNo 和 vehicleType 不能为空');
      if (!(body.loadTon > 0)) throw new TmsError('loadTon 必须大于 0');
      for (const key of ['plateType', 'ownerName', 'roadTransportNo', 'insuranceExpire', 'status', 'remark']) if (args[key] !== undefined) body[key] = String(args[key]).trim();
      if (args.lengthM !== undefined) body.lengthM = toNumber(args.lengthM);
      await client.admin('/tms/vehicle', { method: 'POST', body });
      const { rows } = await client.adminRows('/tms/vehicle/list', { pageNum: 1, pageSize: 100 });
      const created = rows.filter((r) => r.plateNo === body.plateNo).sort((a, b) => Number(b.vehicleId) - Number(a.vehicleId))[0];
      return { created: true, vehicleId: created?.vehicleId ?? null, plateNo: body.plateNo, carrierId: body.carrierId };
    },
  });

  registry.register({
    name: 'vehicle_update',
    label: '修改车辆',
    category: 'masterdata',
    permission: 'write',
    description: '修改车辆档案，只传要改的字段。不能更换所属承运商；plateNo 仍须全系统唯一。',
    parameters: {
      type: 'object',
      properties: { vehicleId: { type: 'integer' }, plateNo: { type: 'string' }, plateType: { type: 'string' }, vehicleType: { type: 'string' }, loadTon: { type: 'number' }, lengthM: { type: 'number' }, ownerName: { type: 'string' }, roadTransportNo: { type: 'string' }, insuranceExpire: { type: 'string' }, status: { type: 'string', enum: ['0', '1'] }, remark: { type: 'string' } },
      required: ['vehicleId'],
      additionalProperties: false,
    },
    handler: async (args) => {
      const vehicleId = requireId(args.vehicleId, 'vehicleId');
      const old = await client.adminData(`/tms/vehicle/${vehicleId}`);
      if (!old) throw new TmsError(`车辆 ${vehicleId} 不存在`);
      const keys = ['plateNo', 'plateType', 'vehicleType', 'loadTon', 'lengthM', 'ownerName', 'roadTransportNo', 'insuranceExpire', 'status', 'remark'];
      const body = { vehicleId, carrierId: old.carrierId };
      for (const key of keys) if (old[key] !== undefined && old[key] !== null) body[key] = old[key];
      for (const key of keys) if (args[key] !== undefined) body[key] = ['loadTon', 'lengthM'].includes(key) ? Number(args[key]) : String(args[key]).trim();
      await client.admin('/tms/vehicle', { method: 'PUT', body });
      const updated = await client.adminData(`/tms/vehicle/${vehicleId}`).catch(() => null);
      return { vehicleId, updated: true, plateNo: updated?.plateNo || body.plateNo, vehicleType: updated?.vehicleType || body.vehicleType, loadTon: updated?.loadTon ?? body.loadTon };
    },
  });

  registry.register({
    name: 'vehicle_delete',
    label: '删除车辆',
    category: 'masterdata',
    permission: 'write',
    description: '删除车辆档案。存在待提货（20）运单的车辆会被拒绝；删除时会自动解除司机的默认车辆引用。',
    parameters: { type: 'object', properties: { vehicleId: { type: 'integer' } }, required: ['vehicleId'], additionalProperties: false },
    handler: async (args) => {
      const vehicleId = requireId(args.vehicleId, 'vehicleId');
      const old = await client.adminData(`/tms/vehicle/${vehicleId}`);
      if (!old) throw new TmsError(`车辆 ${vehicleId} 不存在`);
      await client.admin(`/tms/vehicle/${vehicleId}`, { method: 'DELETE' });
      return { vehicleId, plateNo: old.plateNo, deleted: true };
    },
  });

  // 工具层用户权限：同名工具必须在映射表中声明其依赖的若依权限点。
  for (const tool of registry.list()) {
    const requiredPermissions = TMS_TOOL_PERMISSIONS[tool.name];
    if (!requiredPermissions) throw new Error(`工具 ${tool.name} 缺少 requiredPermissions 映射`);
  }
  for (const [name, requiredPermissions] of Object.entries(TMS_TOOL_PERMISSIONS)) {
    const tool = registry.get(name);
    if (!tool) throw new Error(`权限映射引用了未注册工具：${name}`);
    tool.requiredPermissions = [...requiredPermissions];
  }
}

async function findCarrier(client, carrierId) {
  // 用列表接口核对承运商是否存在，避免模型编造 ID
  const { rows } = await client.adminRows('/tms/carrier/list', { pageNum: 1, pageSize: 100 });
  return rows.find((c) => Number(c.carrierId) === Number(carrierId)) || null;
}

async function validateLoadItems(client, rawItems) {
  if (!Array.isArray(rawItems) || !rawItems.length) throw new TmsError('items 不能为空');
  if (rawItems.length > 20) throw new TmsError('一次最多配载 20 条订单明细');
  const dispatchable = await client.adminData('/tms/order/dispatchable');
  const map = new Map();
  for (const order of Array.isArray(dispatchable) ? dispatchable : []) {
    for (const detail of order.orderDetailList || []) {
      const remain =
        detail.remainQty !== undefined && detail.remainQty !== null
          ? Number(detail.remainQty)
          : Number(detail.planQty || 0) - Number(detail.dispatchedQty || 0);
      map.set(Number(detail.detailId), { order, detail, remain });
    }
  }
  return rawItems.map((item) => {
    const orderDetailId = requireId(item.orderDetailId, 'orderDetailId');
    const loadQty = toNumber(item.loadQty);
    const hit = map.get(orderDetailId);
    if (!hit) throw new TmsError(`订单明细 ${orderDetailId} 不存在或已无可配载余量，请用 dispatchable_orders 重新查询`);
    if (!(loadQty > 0)) throw new TmsError(`明细 ${orderDetailId} 的配载数量必须大于 0`);
    if (loadQty > hit.remain) {
      throw new TmsError(`明细 ${orderDetailId}（${hit.detail.goodsName}）只剩 ${hit.remain} 可配载，本次要求 ${loadQty}`);
    }
    return {
      orderDetailId,
      orderId: hit.order.orderId,
      goodsName: hit.detail.goodsName,
      loadQty,
      remainAfter: round(hit.remain - loadQty),
    };
  });
}

function round(value) {
  return Math.round(value * 1000) / 1000;
}

function formatDateTime(date) {
  const pad = (n) => String(n).padStart(2, '0');
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}`;
}
