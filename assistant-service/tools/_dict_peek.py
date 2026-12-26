import pymysql

conn = pymysql.connect(host="127.0.0.1", port=3307, user="root", password="123456", database="ry-vue", charset="utf8mb4")
with conn.cursor() as cur:
    cur.execute("select dict_type, dict_label, dict_value from sys_dict_data where dict_type like 'tms%%' order by dict_type, dict_sort")
    for row in cur.fetchall():
        print(row)
conn.close()
