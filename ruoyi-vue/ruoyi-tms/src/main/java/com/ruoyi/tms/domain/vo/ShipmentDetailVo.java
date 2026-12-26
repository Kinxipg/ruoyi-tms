package com.ruoyi.tms.domain.vo;

import java.io.Serializable;
import java.util.List;
import com.ruoyi.tms.domain.TmsPodRecord;
import com.ruoyi.tms.domain.TmsShipment;
import com.ruoyi.tms.domain.TmsShipmentLoad;

/**
 * 运单详情视图（管理端 / 承运商端共用）
 *
 * @author ruoyi
 */
public class ShipmentDetailVo implements Serializable
{
    private static final long serialVersionUID = 1L;

    /** 运单主体 */
    private TmsShipment shipment;

    /** 承运商名称 */
    private String carrierName;

    /** 配载明细 */
    private List<TmsShipmentLoad> loadList;

    /** 磅单记录（可能为空） */
    private TmsPodRecord pod;

    /** 当前状态下的可执行动作：accept/assign/pickup/pod/audit（供前端按钮展示，后端仍会二次校验） */
    private List<String> actions;

    public TmsShipment getShipment()
    {
        return shipment;
    }

    public void setShipment(TmsShipment shipment)
    {
        this.shipment = shipment;
    }

    public String getCarrierName()
    {
        return carrierName;
    }

    public void setCarrierName(String carrierName)
    {
        this.carrierName = carrierName;
    }

    public List<TmsShipmentLoad> getLoadList()
    {
        return loadList;
    }

    public void setLoadList(List<TmsShipmentLoad> loadList)
    {
        this.loadList = loadList;
    }

    public TmsPodRecord getPod()
    {
        return pod;
    }

    public void setPod(TmsPodRecord pod)
    {
        this.pod = pod;
    }

    public List<String> getActions()
    {
        return actions;
    }

    public void setActions(List<String> actions)
    {
        this.actions = actions;
    }
}
