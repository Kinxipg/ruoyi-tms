/**
 * 内核级计划工具：不接触 TMS 业务数据，只维护当前会话的 plan 字段。
 * 与业务工具分开，便于内核复用到其它业务场景。
 */

export function registerPlanTools(registry) {
  registry.register({
    name: 'plan_update',
    label: '更新执行计划',
    category: 'plan',
    permission: 'read',
    description:
      '维护当前对话的任务计划清单。复杂任务开始时先写计划，每完成一步就更新状态（pending 待办 / doing 进行中 / done 已完成），最多 30 项。此工具只更新会话里的计划，不修改业务数据。',
    parameters: {
      type: 'object',
      properties: {
        items: {
          type: 'array',
          maxItems: 30,
          description: '完整的计划清单（每次都传全量，不是增量）',
          items: {
            type: 'object',
            properties: {
              title: { type: 'string', description: '步骤标题，简短具体' },
              status: { type: 'string', enum: ['pending', 'doing', 'done'], description: 'pending 待办 / doing 进行中 / done 已完成' },
              note: { type: 'string', description: '可选备注，例如结果或阻塞原因' },
            },
            required: ['title', 'status'],
            additionalProperties: false,
          },
        },
      },
      required: ['items'],
      additionalProperties: false,
    },
    handler: async (args, ctx) => {
      if (!Array.isArray(args.items)) throw new Error('items 必须是数组');
      if (args.items.length > 30) throw new Error('计划最多 30 项');
      const items = args.items.map((item, index) => {
        const title = String(item?.title ?? '').trim();
        if (!title) throw new Error(`第 ${index + 1} 项计划缺少 title`);
        const status = String(item?.status ?? 'pending');
        if (!['pending', 'doing', 'done'].includes(status)) {
          throw new Error(`第 ${index + 1} 项计划 status 只能是 pending / doing / done`);
        }
        return {
          id: `p${index + 1}`,
          title: title.slice(0, 120),
          status,
          note: String(item?.note ?? '').trim().slice(0, 300),
        };
      });
      if (!ctx?.session) throw new Error('当前执行上下文没有会话，无法更新计划');
      ctx.session.plan = items;
      const done = items.filter((item) => item.status === 'done').length;
      return {
        items,
        summary: `计划已更新：共 ${items.length} 项，已完成 ${done} 项`,
      };
    },
  });
}
