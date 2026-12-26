package com.ruoyi.tms.util;

import java.text.SimpleDateFormat;
import java.util.Date;

/**
 * 身份证号校验工具（GB 11643-1999 十八位公民身份号码）。
 *
 * <p>只做"格式 + 校验位"两件事：长度 18、前 17 位为数字、第 18 位为数字或 X、
 * 出生日期合法、末位校验码与加权和一致。不对外提供解析服务，避免把身份证号当业务主键使用。</p>
 *
 * @author ruoyi
 */
public class IdCardUtils
{
    /** 加权因子 */
    private static final int[] WEIGHT = {7, 9, 10, 5, 8, 4, 2, 1, 6, 3, 7, 9, 10, 5, 8, 4, 2};

    /** 校验码字符（下标为加权和 mod 11） */
    private static final char[] CHECK_CODE = {'1', '0', 'X', '9', '8', '7', '6', '5', '4', '3', '2'};

    private IdCardUtils()
    {
    }

    /**
     * 校验 18 位身份证号是否合法。
     *
     * @param idCard 身份证号
     * @return true 合法；false 长度、字符、出生日期或校验位不合法
     */
    public static boolean isValid(String idCard)
    {
        if (idCard == null)
        {
            return false;
        }
        String value = idCard.trim().toUpperCase();
        if (value.length() != 18)
        {
            return false;
        }
        for (int i = 0; i < 17; i++)
        {
            if (!Character.isDigit(value.charAt(i)))
            {
                return false;
            }
        }
        char last = value.charAt(17);
        if (!Character.isDigit(last) && last != 'X')
        {
            return false;
        }
        // 出生日期必须真实存在（月 01-12、日 01-31 且能构造出该日期）
        String birthday = value.substring(6, 14);
        SimpleDateFormat format = new SimpleDateFormat("yyyyMMdd");
        format.setLenient(false);
        try
        {
            Date date = format.parse(birthday);
            int year = Integer.parseInt(birthday.substring(0, 4));
            if (year < 1900 || date.after(new Date()))
            {
                return false;
            }
        }
        catch (Exception e)
        {
            return false;
        }
        return last == checkCode(value);
    }

    /**
     * 按前 17 位计算校验位。
     *
     * @param idCard 至少 17 位的身份证号
     * @return 期望的末位校验字符
     */
    public static char checkCode(String idCard)
    {
        int sum = 0;
        for (int i = 0; i < 17; i++)
        {
            sum += (idCard.charAt(i) - '0') * WEIGHT[i];
        }
        return CHECK_CODE[sum % 11];
    }
}
