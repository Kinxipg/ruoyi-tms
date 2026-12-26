<template>
  <div class="app-container">
    <el-form :model="queryParams" ref="queryForm" size="small" :inline="true" v-show="showSearch" label-width="92px">
      <el-form-item label="运单号" prop="shipmentNo">
        <el-input v-model="queryParams.shipmentNo" placeholder="请输入运单号" clearable style="width: 200px" @keyup.enter.native="handleQuery" />
      </el-form-item>
      <el-form-item label="承运商" prop="carrierId">
        <el-select v-model="queryParams.carrierId" placeholder="请选择承运商" clearable style="width: 200px">
          <el-option v-for="item in carrierList" :key="item.carrierId" :label="item.carrierName" :value="item.carrierId" />
        </el-select>
      </el-form-item>
      <el-form-item label="运单状态" prop="status">
        <el-select v-model="queryParams.status" placeholder="请选择状态" clearable style="width: 200px">
          <el-option v-for="dict in dict.type.tms_shipment_status" :key="dict.value" :label="dict.label" :value="dict.value" />
        </el-select>
      </el-form-item>
      <el-form-item label="司机" prop="driverName">
        <el-input v-model="queryParams.driverName" placeholder="司机姓名" clearable style="width: 150px" @keyup.enter.native="handleQuery" />
      </el-form-item>
      <el-form-item label="车牌号" prop="plateNo">
        <el-input v-model="queryParams.plateNo" placeholder="车牌号" clearable style="width: 140px" @keyup.enter.native="handleQuery" />
      </el-form-item>
      <el-form-item>
        <el-button type="primary" icon="el-icon-search" size="mini" @click="handleQuery">搜索</el-button>
        <el-button icon="el-icon-refresh" size="mini" @click="resetQuery">重置</el-button>
      </el-form-item>
    </el-form>

    <el-row :gutter="10" class="mb8">
      <el-col :span="1.5">
        <el-button type="primary" plain icon="el-icon-plus" size="mini" @click="handleAdd" v-hasPermi="['tms:shipment:add']">新建运单</el-button>
      </el-col>
      <el-col :span="1.5">
        <el-button type="danger" plain icon="el-icon-delete" size="mini" :disabled="multiple" @click="handleDelete" v-hasPermi="['tms:shipment:remove']">删除</el-button>
      </el-col>
      <el-col :span="1.5">
        <el-button type="warning" plain icon="el-icon-download" size="mini" @click="handleExport" v-hasPermi="['tms:shipment:export']">导出</el-button>
      </el-col>
      <right-toolbar :showSearch.sync="showSearch" @queryTable="getList"></right-toolbar>
    </el-row>

    <el-table v-loading="loading" :data="shipmentList" class="ship-table" @selection-change="handleSelectionChange">
      <el-table-column type="selection" width="44" align="center" />
      <el-table-column label="运单ID" align="center" prop="shipmentId" width="75" />
      <el-table-column label="运单号" align="center" prop="shipmentNo" width="165">
        <template slot-scope="scope">
          <el-link type="primary" :underline="false" @click="handleDetail(scope.row)">{{ scope.row.shipmentNo }}</el-link>
        </template>
      </el-table-column>
      <el-table-column label="承运商名称" align="center" prop="carrierName" min-width="130" :show-overflow-tooltip="true" />
      <el-table-column label="司机姓名" align="center" prop="driverName" width="90">
        <template slot-scope="scope">{{ scope.row.driverName || '-' }}</template>
      </el-table-column>
      <el-table-column label="司机电话" align="center" prop="driverPhone" width="115">
        <template slot-scope="scope">{{ scope.row.driverPhone || '-' }}</template>
      </el-table-column>
      <el-table-column label="车牌号" align="center" prop="plateNo" width="95">
        <template slot-scope="scope">{{ scope.row.plateNo || '-' }}</template>
      </el-table-column>
      <el-table-column label="运输类型" align="center" prop="transportType" width="85">
        <template slot-scope="scope">
          <dict-tag :options="dict.type.tms_transport_type" :value="scope.row.transportType" />
        </template>
      </el-table-column>
      <el-table-column label="运单状态" align="center" prop="status" width="85">
        <template slot-scope="scope">
          <dict-tag :options="dict.type.tms_shipment_status" :value="scope.row.status" />
        </template>
      </el-table-column>
      <el-table-column label="回单状态" align="center" prop="auditStatus" width="85">
        <template slot-scope="scope">
          <el-tag v-if="scope.row.auditStatus === '0'" type="warning" size="small">待审核</el-tag>
          <el-tag v-else-if="scope.row.auditStatus === '1'" type="success" size="small">已通过</el-tag>
          <el-tag v-else-if="scope.row.auditStatus === '2'" type="danger" size="small">已驳回</el-tag>
          <span v-else>-</span>
        </template>
      </el-table-column>
      <el-table-column label="签收时间" align="center" prop="signTime" width="155">
        <template slot-scope="scope">
          <span>{{ scope.row.signTime ? parseTime(scope.row.signTime, '{y}-{m}-{d} {h}:{i}') : '-' }}</span>
        </template>
      </el-table-column>
      <el-table-column label="操作" align="center" width="235" class-name="small-padding fixed-width" fixed="right">
        <template slot-scope="scope">
          <el-button size="mini" type="text" icon="el-icon-view" @click="handleDetail(scope.row)" v-hasPermi="['tms:shipment:query']">详情</el-button>
          <el-button v-if="scope.row.status === '20'" size="mini" type="text" icon="el-icon-edit" @click="handleEdit(scope.row)" v-hasPermi="['tms:shipment:edit']">修改</el-button>
          <el-button size="mini" type="text" icon="el-icon-time" @click="handleTimeline(scope.row)" v-hasPermi="['tms:shipment:query']">流转</el-button>
          <el-button
            v-if="scope.row.status === '20' && !scope.row.driverId"
            size="mini"
            type="text"
            icon="el-icon-delete"
            @click="handleDelete(scope.row)"
            v-hasPermi="['tms:shipment:remove']"
          >删除</el-button>
        </template>
      </el-table-column>
    </el-table>

    <pagination v-show="total > 0" :total="total" :page.sync="queryParams.pageNum" :limit.sync="queryParams.pageSize" @pagination="getList" />

    <!-- 运单流转记录时间轴 -->
    <el-drawer
      title="运单流转记录"
      :visible.sync="timelineOpen"
      size="480px"
      direction="rtl"
      :append-to-body="true"
      custom-class="shipment-timeline-drawer"
    >
      <div class="timeline-wrap" v-loading="timelineLoading">
        <div class="timeline-no" v-if="timelineShipmentNo">运单号：{{ timelineShipmentNo }}</div>
        <el-timeline v-if="timelineList.length">
          <el-timeline-item
            v-for="item in timelineList"
            :key="item.logId"
            :type="timelineType(item)"
            :timestamp="item.createTime"
            placement="top"
          >
            <div class="timeline-head">
              <span class="timeline-action">{{ timelineAction(item) }}</span>
              <el-tag :type="timelineTagType(item)" size="mini">
                {{ timelineFrom(item) }} → {{ timelineTo(item) }}
              </el-tag>
            </div>
            <div class="timeline-content">{{ item.content || '-' }}</div>
            <div class="timeline-meta">{{ item.operator || '-' }} · {{ item.createTime }}</div>
          </el-timeline-item>
        </el-timeline>
        <el-empty v-else description="暂无流转记录" />
      </div>
    </el-drawer>

    <!-- 修改运单（待提货且未派车状态允许修改运输方式/计划总重量/备注） -->
    <el-dialog title="修改运单信息" :visible.sync="editOpen" width="520px" append-to-body>
      <el-form ref="editForm" :model="editForm" label-width="100px" size="small">
        <el-form-item label="运单号">{{ editForm.shipmentNo }}</el-form-item>
        <el-form-item label="运输类型">
          <el-select v-model="editForm.transportType" style="width:100%">
            <el-option v-for="dict in dict.type.tms_transport_type" :key="dict.value" :label="dict.label" :value="dict.value" />
          </el-select>
        </el-form-item>
        <el-form-item label="计划总重量">
          <el-input-number v-model="editForm.planTotalWeight" :min="0.001" :precision="3" controls-position="right" style="width:100%" />
        </el-form-item>
        <el-form-item label="备注">
          <el-input v-model="editForm.remark" type="textarea" :rows="3" maxlength="200" />
        </el-form-item>
      </el-form>
      <div slot="footer" class="dialog-footer">
        <el-button type="primary" @click="submitEdit">保 存</el-button>
        <el-button @click="editOpen = false">取 消</el-button>
      </div>
    </el-dialog>
  </div>
</template>

<script>
import { listShipment, delShipment, getShipmentTimeline, updateShipment } from "@/api/tms/shipment";
import { listCarrier } from "@/api/tms/carrier";
import { actionText, actionType, actionTagType, statusText } from "./timelineStatus";

export default {
  name: "TmsShipment",
  dicts: ["tms_shipment_status", "tms_transport_type"],
  data() {
    return {
      loading: true,
      ids: [],
      single: true,
      multiple: true,
      showSearch: true,
      total: 0,
      shipmentList: [],
      carrierList: [],
      timelineOpen: false,
      timelineLoading: false,
      timelineList: [],
      timelineShipmentNo: undefined,
      queryParams: {
        pageNum: 1,
        pageSize: 10,
        shipmentNo: undefined,
        carrierId: undefined,
        status: undefined,
        driverName: undefined,
        plateNo: undefined
      },
      editOpen: false,
      editForm: {}
    };
  },
  created() {
    this.getList();
    this.getCarrierList();
  },
  methods: {
    getList() {
      this.loading = true;
      listShipment(this.queryParams).then(response => {
        this.shipmentList = response.rows;
        this.total = response.total;
        this.loading = false;
      }).catch(() => {
        this.loading = false;
      });
    },
    getCarrierList() {
      listCarrier({ pageNum: 1, pageSize: 999 }).then(response => {
        this.carrierList = response.rows;
      });
    },
    cancel() {
      this.$tab.closePage();
    },
    handleQuery() {
      this.queryParams.pageNum = 1;
      this.getList();
    },
    resetQuery() {
      this.resetForm("queryForm");
      this.handleQuery();
    },
    handleSelectionChange(selection) {
      this.ids = selection.map(item => item.shipmentId);
      this.single = selection.length != 1;
      this.multiple = !selection.length;
    },
    handleAdd() {
      this.$router.push({ path: "/tms/shipment-create" });
    },
    handleEdit(row) {
      this.editForm = {
        shipmentId: row.shipmentId,
        shipmentNo: row.shipmentNo,
        transportType: row.transportType || '整车',
        planTotalWeight: row.planTotalWeight,
        remark: row.remark
      };
      this.editOpen = true;
    },
    submitEdit() {
      updateShipment(this.editForm).then(() => {
        this.$modal.msgSuccess("修改成功");
        this.editOpen = false;
        this.getList();
      });
    },
    handleDetail(row) {
      this.$router.push({ path: "/tms/shipment-detail", query: { shipmentId: row.shipmentId } });
    },
    // 打开流转记录抽屉并拉取时间轴
    handleTimeline(row) {
      this.timelineShipmentNo = row.shipmentNo;
      this.timelineList = [];
      this.timelineOpen = true;
      this.timelineLoading = true;
      getShipmentTimeline(row.shipmentId).then(response => {
        this.timelineList = response.data || [];
        this.timelineLoading = false;
      }).catch(() => {
        this.timelineLoading = false;
      });
    },
    timelineType(item) {
      return actionType(item.action, item.toStatus);
    },
    timelineTagType(item) {
      return actionTagType(item.action, item.toStatus);
    },
    timelineAction(item) {
      return actionText(item.action);
    },
    timelineFrom(item) {
      // 创建节点没有“变更前状态”，显示“创建”比“—/未知”更清楚
      return item.fromStatus ? statusText(item.fromStatus) : '创建';
    },
    timelineTo(item) {
      return statusText(item.toStatus);
    },
    handleDelete(row) {
      const isRow = !!(row && row.shipmentId);
      const shipmentIds = isRow ? row.shipmentId : this.ids;
      const shipmentNos = isRow
        ? [row.shipmentNo]
        : this.shipmentList.filter(item => this.ids.indexOf(item.shipmentId) !== -1).map(item => item.shipmentNo);
      const displayNos = shipmentNos.filter(Boolean);
      const label = displayNos.length ? displayNos.join('、') : shipmentIds;
      this.$modal.confirm('是否确认删除运单编号为"' + label + '"的数据项？').then(function () {
        return delShipment(shipmentIds);
      }).then(() => {
        this.getList();
        this.$modal.msgSuccess("删除成功");
      }).catch(() => {});
    },
    handleExport() {
      this.download("tms/shipment/export", {
        ...this.queryParams
      }, `shipment_${new Date().getTime()}.xlsx`);
    }
  }
};
</script>

<style scoped>
.ship-table ::v-deep .cell {
  font-size: 13px;
  line-height: 20px;
  white-space: nowrap;
}
.timeline-wrap {
  padding: 0 20px 20px;
  min-height: 200px;
}
.timeline-no {
  font-size: 13px;
  color: #909399;
  padding: 4px 0 16px;
  border-bottom: 1px solid #ebeef5;
  margin-bottom: 16px;
}
.timeline-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 6px;
}
.timeline-action {
  font-size: 14px;
  font-weight: 600;
  color: #303133;
}
.timeline-content {
  font-size: 13px;
  line-height: 20px;
  color: #606266;
  word-break: break-all;
}
.timeline-meta {
  margin-top: 6px;
  font-size: 12px;
  color: #909399;
}
</style>
<style>
.shipment-table .cell {
  font-size: 13px;
  line-height: 20px;
  white-space: nowrap;
}
</style>
