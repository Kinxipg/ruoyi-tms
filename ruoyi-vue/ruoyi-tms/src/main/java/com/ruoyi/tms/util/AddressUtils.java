package com.ruoyi.tms.util;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.util.Arrays;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import com.ruoyi.common.utils.StringUtils;

/**
 * 地址解析与运距估算工具
 *
 * 说明：简化版 TMS 不接入外部地图服务，这里用"省级/市级名称词典 + 主要城市经纬度"做离线推算，
 * 完全满足 A-01/A-03 验收（地址自动拆分省市区 + 距离自动估算并允许人工修改）。
 *
 * @author ruoyi
 */
public class AddressUtils
{
    /** 34 个省级行政区（短名） */
    private static final String[] PROVINCES = { "北京", "天津", "上海", "重庆", "河北", "山西", "内蒙古", "辽宁", "吉林", "黑龙江",
            "江苏", "浙江", "安徽", "福建", "江西", "山东", "河南", "湖北", "湖南", "广东", "广西", "海南", "四川", "贵州", "云南",
            "西藏", "陕西", "甘肃", "青海", "宁夏", "新疆", "台湾", "香港", "澳门" };

    /** 直辖市：省级与市级同名 */
    private static final List<String> MUNICIPALITIES = Arrays.asList("北京", "天津", "上海", "重庆");

    /** 主要城市中心点经纬度（lat, lng），用于运距估算 */
    private static final Map<String, double[]> CITY_GEO = new HashMap<String, double[]>();

    /** 地级名称 -> 省级名称，用于"只给出市"时补全省份 */
    private static final Map<String, String> CITY_PROVINCE = new HashMap<String, String>();

    private static final Pattern CITY_PATTERN = Pattern.compile("^([\\u4e00-\\u9fa5]{2,12}?)(市|自治州|地区|盟)");

    private static final Pattern DISTRICT_PATTERN = Pattern.compile("^([\\u4e00-\\u9fa5]{2,12}?)(区|县|旗|市|镇)");

    static
    {
        put("北京", 39.9042, 116.4074, "北京");
        put("天津", 39.3434, 117.3616, "天津");
        put("上海", 31.2304, 121.4737, "上海");
        put("重庆", 29.5630, 106.5516, "重庆");
        put("石家庄", 38.0428, 114.5149, "河北");
        put("唐山", 39.6304, 118.1802, "河北");
        put("保定", 38.8740, 115.4646, "河北");
        put("邯郸", 36.6253, 114.5391, "河北");
        put("太原", 37.8706, 112.5489, "山西");
        put("大同", 40.0768, 113.3001, "山西");
        put("呼和浩特", 40.8414, 111.7519, "内蒙古");
        put("包头", 40.6574, 109.8403, "内蒙古");
        put("沈阳", 41.8057, 123.4315, "辽宁");
        put("大连", 38.9140, 121.6147, "辽宁");
        put("鞍山", 41.1086, 122.9946, "辽宁");
        put("长春", 43.8171, 125.3235, "吉林");
        put("吉林", 43.8378, 126.5495, "吉林");
        put("哈尔滨", 45.8038, 126.5350, "黑龙江");
        put("大庆", 46.5891, 125.1035, "黑龙江");
        put("南京", 32.0603, 118.7969, "江苏");
        put("苏州", 31.2990, 120.5853, "江苏");
        put("无锡", 31.4912, 120.3119, "江苏");
        put("常州", 31.8107, 119.9741, "江苏");
        put("南通", 31.9802, 120.8943, "江苏");
        put("徐州", 34.2058, 117.2843, "江苏");
        put("扬州", 32.3942, 119.4129, "江苏");
        put("盐城", 33.3496, 120.1614, "江苏");
        put("杭州", 30.2741, 120.1551, "浙江");
        put("宁波", 29.8683, 121.5440, "浙江");
        put("温州", 27.9938, 120.6994, "浙江");
        put("嘉兴", 30.7522, 120.7500, "浙江");
        put("绍兴", 30.0303, 120.5802, "浙江");
        put("金华", 29.0784, 119.6474, "浙江");
        put("台州", 28.6564, 121.4207, "浙江");
        put("湖州", 30.8927, 120.0862, "浙江");
        put("合肥", 31.8206, 117.2272, "安徽");
        put("芜湖", 31.3525, 118.4331, "安徽");
        put("福州", 26.0745, 119.2965, "福建");
        put("厦门", 24.4798, 118.0894, "福建");
        put("泉州", 24.8741, 118.6757, "福建");
        put("漳州", 24.5130, 117.6471, "福建");
        put("南昌", 28.6820, 115.8579, "江西");
        put("赣州", 25.8310, 114.9333, "江西");
        put("济南", 36.6512, 117.1201, "山东");
        put("青岛", 36.0671, 120.3826, "山东");
        put("烟台", 37.4638, 121.4479, "山东");
        put("潍坊", 36.7069, 119.1618, "山东");
        put("淄博", 36.8131, 118.0548, "山东");
        put("临沂", 35.1042, 118.3563, "山东");
        put("郑州", 34.7466, 113.6253, "河南");
        put("洛阳", 34.6197, 112.4540, "河南");
        put("武汉", 30.5928, 114.3055, "湖北");
        put("宜昌", 30.6919, 111.2865, "湖北");
        put("襄阳", 32.0090, 112.1220, "湖北");
        put("长沙", 28.2282, 112.9388, "湖南");
        put("株洲", 27.8274, 113.1340, "湖南");
        put("广州", 23.1291, 113.2644, "广东");
        put("深圳", 22.5431, 114.0579, "广东");
        put("东莞", 23.0207, 113.7518, "广东");
        put("佛山", 23.0219, 113.1214, "广东");
        put("珠海", 22.2707, 113.5767, "广东");
        put("中山", 22.5176, 113.3928, "广东");
        put("汕头", 23.3535, 116.6822, "广东");
        put("南宁", 22.8170, 108.3665, "广西");
        put("柳州", 24.3255, 109.4154, "广西");
        put("海口", 20.0444, 110.1999, "海南");
        put("三亚", 18.2528, 109.5119, "海南");
        put("成都", 30.5728, 104.0668, "四川");
        put("绵阳", 31.4675, 104.6796, "四川");
        put("宜宾", 28.7602, 104.6308, "四川");
        put("贵阳", 26.6470, 106.6302, "贵州");
        put("遵义", 27.7257, 106.9270, "贵州");
        put("昆明", 25.0389, 102.7183, "云南");
        put("曲靖", 25.4900, 103.7966, "云南");
        put("拉萨", 29.6520, 91.1721, "西藏");
        put("西安", 34.3416, 108.9398, "陕西");
        put("咸阳", 34.3330, 108.7093, "陕西");
        put("宝鸡", 34.3610, 107.2372, "陕西");
        put("兰州", 36.0611, 103.8343, "甘肃");
        put("西宁", 36.6171, 101.7782, "青海");
        put("银川", 38.4872, 106.2310, "宁夏");
        put("乌鲁木齐", 43.8256, 87.6168, "新疆");
    }

    private static void put(String city, double lat, double lng, String province)
    {
        CITY_GEO.put(city, new double[] { lat, lng });
        CITY_PROVINCE.put(city, province);
    }

    /**
     * 解析地址：返回 province / city / district / detail 四段
     */
    public static Map<String, String> parse(String address)
    {
        Map<String, String> result = new LinkedHashMap<String, String>();
        result.put("province", "");
        result.put("city", "");
        result.put("district", "");
        result.put("detail", "");
        if (StringUtils.isEmpty(address))
        {
            return result;
        }

        String text = address.trim().replaceAll("\\s+", "");

        // 1. 省级
        String province = "";
        for (String p : PROVINCES)
        {
            if (text.startsWith(p))
            {
                province = p;
                break;
            }
        }
        if (StringUtils.isEmpty(province))
        {
            // 允许地址不带省份，直接用城市反查
            String cityOnly = matchCity(text);
            if (StringUtils.isNotEmpty(cityOnly) && CITY_PROVINCE.containsKey(cityOnly))
            {
                province = CITY_PROVINCE.get(cityOnly);
            }
        }

        if (StringUtils.isNotEmpty(province))
        {
            result.put("province", province + (MUNICIPALITIES.contains(province) ? "市" : "省"));
            if (MUNICIPALITIES.contains(province) && text.startsWith(province))
            {
                // 直辖市：省=市
                text = text.substring(province.length());
                if (text.startsWith("市"))
                {
                    text = text.substring(1);
                }
                result.put("city", province + "市");
            }
            else if (text.startsWith(province))
            {
                text = text.substring(province.length());
                text = stripPrefix(text, "省", "自治区", "壮族自治区", "回族自治区", "维吾尔自治区");
            }
        }

        // 2. 市级
        if (StringUtils.isEmpty(result.get("city")))
        {
            Matcher cityMatcher = CITY_PATTERN.matcher(text);
            if (cityMatcher.find())
            {
                result.put("city", cityMatcher.group(1) + "市");
                text = text.substring(cityMatcher.group(0).length());
            }
        }

        // 3. 区县级
        Matcher districtMatcher = DISTRICT_PATTERN.matcher(text);
        if (districtMatcher.find())
        {
            result.put("district", districtMatcher.group(1) + districtMatcher.group(2));
            text = text.substring(districtMatcher.group(0).length());
        }

        // 4. 剩余作为详细地址
        result.put("detail", text);
        return result;
    }

    private static String stripPrefix(String text, String... prefixes)
    {
        for (String prefix : prefixes)
        {
            if (text.startsWith(prefix))
            {
                return text.substring(prefix.length());
            }
        }
        return text;
    }

    private static String matchCity(String text)
    {
        Matcher matcher = CITY_PATTERN.matcher(text);
        if (matcher.find())
        {
            return matcher.group(1);
        }
        // 直辖市
        for (String m : MUNICIPALITIES)
        {
            if (text.startsWith(m))
            {
                return m;
            }
        }
        return null;
    }

    /**
     * 从地址中提取可识别城市名（先按"市"截断，再全串包含匹配）
     */
    public static String detectCity(String address)
    {
        if (StringUtils.isEmpty(address))
        {
            return null;
        }
        String text = address.trim().replaceAll("\\s+", "");
        String city = matchCity(text);
        if (StringUtils.isNotEmpty(city) && CITY_GEO.containsKey(city))
        {
            return city;
        }
        for (String key : CITY_GEO.keySet())
        {
            if (text.contains(key))
            {
                return key;
            }
        }
        return null;
    }

    /**
     * 估算两地公路运距（公里）：球面距离 × 1.2 道路系数
     *
     * @return 无法识别城市时返回 null
     */
    public static BigDecimal estimateDistance(String shipAddress, String recvAddress)
    {
        String from = detectCity(shipAddress);
        String to = detectCity(recvAddress);
        if (from == null || to == null)
        {
            return null;
        }
        double[] a = CITY_GEO.get(from);
        double[] b = CITY_GEO.get(to);
        double km = haversine(a[0], a[1], b[0], b[1]) * 1.2;
        return BigDecimal.valueOf(km).setScale(1, RoundingMode.HALF_UP);
    }

    private static double haversine(double lat1, double lng1, double lat2, double lng2)
    {
        double earthRadius = 6371.0;
        double dLat = Math.toRadians(lat2 - lat1);
        double dLng = Math.toRadians(lng2 - lng1);
        double h = Math.sin(dLat / 2) * Math.sin(dLat / 2)
                + Math.cos(Math.toRadians(lat1)) * Math.cos(Math.toRadians(lat2)) * Math.sin(dLng / 2) * Math.sin(dLng / 2);
        return 2 * earthRadius * Math.asin(Math.sqrt(h));
    }
}
