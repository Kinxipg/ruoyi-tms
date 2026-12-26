#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""补测：回单签收数量 == 计划总重量时不传复磅照片可直接提交成功（与 planShipQty 与计划总重量不同的两种口径都验证）。"""
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import full_pdf_acceptance as m  # noqa: E402

admin_tok = m.login_sys('admin', 'admin123')
tag = 'EQ' + m.uuid.uuid4().hex[:6].upper()
c_id = d_id = v_id = None
sids, oids = [], []
out = []

try:
    # 建承运商+司机+车辆
    m.req('POST', '/tms/carrier', admin_tok, json_body={
        'carrierName': '相等复磅测试' + tag, 'carrierCode': 'EQ-' + tag, 'loginName': 'eq' + tag.lower(),
        'password': '111111', 'contactPerson': '张', 'contactPhone': '13911112222', 'status': '0'})
    crows = m.req('GET', '/tms/carrier/list', admin_tok, params={'carrierCode': 'EQ-' + tag}).json().get('rows') or []
    c_id = crows[0]['carrierId']
    m.req('POST', '/tms/driver', admin_tok, json_body={
        'carrierId': c_id, 'driverName': '王司机', 'phone': '13722223333',
        'idCard': m.make_id_card('33010619950505432'), 'licenseNo': m.make_id_card('33010619950505432'),
        'licenseType': 'B2', 'status': '0'})
    dlist = m.req('GET', '/tms/driver/list', admin_tok, params={'carrierId': c_id}).json().get('rows') or []
    d_id = dlist[0]['driverId']
    m.req('POST', '/tms/vehicle', admin_tok, json_body={
        'carrierId': c_id, 'plateNo': ('浙E' + tag[:5]), 'plateType': '黄牌', 'vehicleType': '厢式货车',
        'loadTon': 20, 'status': '0'})
    vlist = m.req('GET', '/tms/vehicle/list', admin_tok, params={'carrierId': c_id}).json().get('rows') or []
    v_id = vlist[0]['vehicleId']

    def run_one_case(label, plan_total_weight, plan_ship_qty, sign_qty, expect_reweight):
        # 单订单 20 吨配载建运单
        cust = '相等客户' + label + tag
        m.req('POST', '/tms/order', admin_tok, json_body={
            'customerName': cust, 'rawAddress': '浙江省宁波市海曙区环城西路88号', 'recvProvince': '江苏省', 'recvCity': '南通市',
            'orderDetailList': [{'goodsName': '钢材', 'planQty': 20, 'packageType': '散装', 'unit': '吨'}]})
        lst = m.req('GET', '/tms/order/list', admin_tok, params={'customerName': cust}).json().get('rows') or []
        oid = lst[0]['orderId']
        oids.append(oid)
        drow = m.req('GET', '/tms/order/%s' % oid, admin_tok).json()['data']['orderDetailList'][0]
        body = {'carrierId': c_id, 'transportType': '整车', 'planTotalWeight': plan_total_weight,
                'items': [{'orderId': oid, 'orderDetailId': drow['detailId'], 'loadQty': 20}]}
        if plan_total_weight is None:
            body.pop('planTotalWeight')
        r = m.req('POST', '/tms/shipment/createByOrders', admin_tok, json_body=body).json()
        assert r.get('code') == 200, r
        sl = m.req('GET', '/tms/shipment/list', admin_tok, params={'carrierId': c_id, 'pageSize': 20}).json().get('rows') or []
        sid = sl[0]['shipmentId']
        sids.append(sid)
        ct = m.login_carrier('eq' + tag.lower(), '111111')
        assert m.req('PUT', '/tms/app/shipment/accept', ct, json_body={'shipmentId': sid}).json().get('code') == 200
        assert m.req('PUT', '/tms/app/shipment/assign', ct, json_body={'shipmentId': sid, 'driverId': d_id, 'vehicleId': v_id}).json().get('code') == 200
        up = m.req('POST', '/tms/app/common/upload', ct, files={'file': ('p.png', m.PNG_1PX, 'image/png')}).json()
        photo = (up.get('data') or {}).get('url') or up.get('url')
        pk_body = {'shipmentId': sid, 'shipTime': time.strftime('%Y-%m-%d %H:%M:%S'), 'companyPodNo': 'P' + tag, 'pickupPhoto': photo}
        if plan_ship_qty is not None:
            pk_body['planShipQty'] = plan_ship_qty
        pk = m.req('PUT', '/tms/app/shipment/pickup', ct, json_body=pk_body).json()
        assert pk.get('code') == 200, pk
        det = m.req('GET', '/tms/app/shipment/%s' % sid, ct).json()['data']['shipment']
        # 提交回单不带 reweightPhoto
        pod = m.req('POST', '/tms/app/shipment/podByUrl', ct, json_body={
            'shipmentId': sid, 'signQty': sign_qty, 'companyPodNo': 'P' + tag, 'signPhoto': photo}).json()
        ok = (pod.get('code') == 200) if not expect_reweight else (pod.get('code') != 200 and '复磅' in str(pod.get('msg')))
        item = {'case': label, 'planTotalWeightInDB': det.get('planTotalWeight'),
                'planTotalWeightReq': plan_total_weight, 'planShipQtyInput': plan_ship_qty,
                'planShipQtyInDB': det.get('planShipQty'), 'signQty': sign_qty, 'expectReweight': expect_reweight,
                'podCode': pod.get('code'), 'msg': pod.get('msg'), 'pass': ok}
        # 无复磅提交后若为通过用例，需检查状态，不重复提交；拒绝用例再补一次带复磅图的成功提交证明“补传即可过”
        if expect_reweight and pod.get('code') != 200:
            photo_rw = m.req('POST', '/tms/app/common/upload', ct, files={'file': ('rw.png', m.PNG_1PX, 'image/png')}).json()
            rw_url = (photo_rw.get('data') or {}).get('url') or photo_rw.get('url')
            pod2 = m.req('POST', '/tms/app/shipment/podByUrl', ct, json_body={
                'shipmentId': sid, 'signQty': sign_qty, 'companyPodNo': 'P' + tag, 'signPhoto': photo, 'reweightPhoto': rw_url}).json()
            item['resubmitWithReweightCode'] = pod2.get('code')
            ok = ok and pod2.get('code') == 200
        out.append(item)
        print(json.dumps(item, ensure_ascii=False), flush=True)

    # 场景 A：计划总重=20、计划发货量=20，签收=20，不传复磅 → 通过
    run_one_case('等量20无需复磅', 20, 20, 20, False)
    # 场景 B：计划总重=20、计划发货量=20，签收=18（<上限20 且 !=总重20）不传复磅 → 拒绝提示复磅，补传复磅图 → 通过
    run_one_case('签收18不等总重20需复磅', 20, 20, 18, True)
    # 场景 C：计划总重=20、提货计划发货量改18，计划总重原等于配载量(20)自动同步为18，签收=18（一致）免复磅通过
    run_one_case('发货量改18同步总重18免复磅', 20, 18, 18, False)
    # 场景 D：未设计划总重（落库NULL），提货计划发货量=18 同步总重18，签收=18（一致）免复磅通过
    run_one_case('总重未设同步发货量18免复磅', None, 18, 18, False)

    # 场景 E：人工把 planTotalWeight 单独改为 25（不同于配载量 20），提货 planShipQty=18 时不覆盖人工总重25，签收18需复磅
    cust = '人工总重' + tag
    m.req('POST', '/tms/order', admin_tok, json_body={
        'customerName': cust, 'rawAddress': '浙江省宁波市海曙区环城西路88号', 'recvProvince': '江苏省', 'recvCity': '南通市',
        'orderDetailList': [{'goodsName': '钢材', 'planQty': 20, 'packageType': '散装', 'unit': '吨'}]})
    oid = m.req('GET', '/tms/order/list', admin_tok, params={'customerName': cust}).json().get('rows')[0]['orderId']
    oids.append(oid)
    drow = m.req('GET', '/tms/order/%s' % oid, admin_tok).json()['data']['orderDetailList'][0]
    m.req('POST', '/tms/shipment/createByOrders', admin_tok, json_body={
        'carrierId': c_id, 'transportType': '整车', 'planTotalWeight': 20,
        'items': [{'orderId': oid, 'orderDetailId': drow['detailId'], 'loadQty': 20}]})
    sid = m.req('GET', '/tms/shipment/list', admin_tok, params={'carrierId': c_id, 'pageSize': 20}).json().get('rows')[0]['shipmentId']
    sids.append(sid)
    m.req('PUT', '/tms/shipment', admin_tok, json_body={'shipmentId': sid, 'transportType': '整车', 'planTotalWeight': 25})
    ct = m.login_carrier('eq' + tag.lower(), '111111')
    m.req('PUT', '/tms/app/shipment/accept', ct, json_body={'shipmentId': sid})
    m.req('PUT', '/tms/app/shipment/assign', ct, json_body={'shipmentId': sid, 'driverId': d_id, 'vehicleId': v_id})
    up = m.req('POST', '/tms/app/common/upload', ct, files={'file': ('p.png', m.PNG_1PX, 'image/png')}).json()
    photo = (up.get('data') or {}).get('url') or up.get('url')
    m.req('PUT', '/tms/app/shipment/pickup', ct, json_body={'shipmentId': sid, 'shipTime': time.strftime('%Y-%m-%d %H:%M:%S'), 'companyPodNo': 'P' + tag, 'pickupPhoto': photo, 'planShipQty': 18})
    det = m.req('GET', '/tms/app/shipment/%s' % sid, ct).json()['data']['shipment']
    pod = m.req('POST', '/tms/app/shipment/podByUrl', ct, json_body={'shipmentId': sid, 'signQty': 18, 'companyPodNo': 'P' + tag, 'signPhoto': photo}).json()
    okE = det.get('planTotalWeight') == 25 and det.get('planShipQty') == 18 and pod.get('code') != 200 and '复磅' in str(pod.get('msg'))
    print(json.dumps({'case': '人工总重25不被提货覆盖需复磅', 'planTotalWeightInDB': det.get('planTotalWeight'), 'planShipQtyInDB': det.get('planShipQty'), 'podCode': pod.get('code'), 'msg': pod.get('msg'), 'pass': okE}, ensure_ascii=False), flush=True)
    out.append({'case': '人工总重25不被提货覆盖需复磅', 'planTotalWeightInDB': det.get('planTotalWeight'), 'pass': okE})
finally:
    import pymysql
    c = pymysql.connect(host='127.0.0.1', port=3307, user='root', password='123456', database='ry-vue', charset='utf8mb4')
    cur = c.cursor()
    for sid in sids:
        cur.execute('DELETE FROM tms_pod_record WHERE shipment_id=%s', (sid,))
        cur.execute('DELETE FROM tms_shipment_load WHERE shipment_id=%s', (sid,))
        cur.execute('DELETE FROM tms_shipment_log WHERE shipment_id=%s', (sid,))
        cur.execute('DELETE FROM tms_shipment WHERE shipment_id=%s', (sid,))
    for oid in oids:
        cur.execute('DELETE FROM tms_order_detail WHERE order_id=%s', (oid,))
        cur.execute('DELETE FROM tms_order WHERE order_id=%s', (oid,))
    if d_id:
        cur.execute('DELETE FROM tms_driver WHERE driver_id=%s', (d_id,))
    if v_id:
        cur.execute('DELETE FROM tms_vehicle WHERE vehicle_id=%s', (v_id,))
    if c_id:
        cur.execute('DELETE FROM tms_carrier WHERE carrier_id=%s', (c_id,))
    c.commit()
    c.close()

(ROOT / '_logs' / 'pod_equal_reweight_test.json').write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding='utf-8')
