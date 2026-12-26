-- 多用户权限修复（2026-12-21）
-- MU-01：回收“普通角色(common)”默认绑定的 85 个系统管理菜单，避免名为普通角色实为系统管理员。
DELETE FROM sys_role_menu WHERE role_id = 2;

-- MU-03：TMS调度员改为“仅本人数据”范围（配合 TmsOrder/TmsShipment 的 @DataScope，
-- 只有通过 create_by 关联到当前登录用户的行可见）。管理员不受影响。
UPDATE sys_role SET data_scope = '5' WHERE role_id = 100;
