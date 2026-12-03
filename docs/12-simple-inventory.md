# 期初入库、后续入库与库存查询

本轮交付两个工作页。成员打开「入库登记」记录实物，打开「库存查询」查看有多少、放在哪。采购收货仍可由管理员按原流程办理。语音助手今后可复用这两条读写路径。

## 从一次盘点开始

1. 管理员在 SimpleUI 的「库位」建立有唯一编码的实际位置，例如 A 柜、B 柜。在「库存查询 → 新增物品」建立物品档案，选定单位。已有档案直接复用。
2. 管理员在后台为经办人或其用户组分配「登记期初和后续入库」（`inventory.record_inbound`）。超级用户已有这个权限。普通登录成员可以查询。
3. 上线前有 13 个烧杯，盘点得到 A 柜 10 个、B 柜 3 个。在「入库登记」选择「期初入库」，分别提交两次。每次填**本库位的实盘数量**。数量为零的库位无需建批次。旧台账数量和文本位置会在页面上作为参考。
4. A 柜新到 2 个，选择「后续入库」，数量填 **2**。查询全部库位得到 **15 个**，其中 A 柜 12、B 柜 3。切换 B 柜，数量列变为「该库位数量」并显示 **3 个**。
5. 每个“物品＋库位”只在第一笔登记时可建期初。请先完成该位置的上线盘点，再登记新到货。如果已经通过采购收货确认了一次，同一批实物已经计入库存；对同批实物再次手工登记会重复增加库存。

`Item.quantity` 和 `Item.location` 保存旧台账资料。迁移无法从一个旧数量推断多个柜子的分布，因此保留旧值，交由经办人盘点。库存页初次出现「0.00／暂无入库记录」表示当前还没有这件物品的已登记批次。登记成功后重新查询即可读到最新余额，系统只对 `StockBatch.quantity` 求和。已有采购批次随迁移直接参与汇总。

## 写入和查询怎样连接

```mermaid
flowchart TD
    F["入库页 submit"] --> FE["recordInbound"]
    FE --> V["POST inbound 视图"]
    V --> S["record_inbound"]
    S --> FORM["InboundForm 校验"]
    FORM --> B[("StockBatch 库存批次")]
    A["SimpleUI 确认收货"] --> P["post_receipt"]
    P --> B
    P --> M[("StockMovement 采购入库流水")]
    Q["库存页 load"] --> C["listStock"]
    C --> R["GET stock 视图"]
    R --> G["stock_page → get_items_with_stock"]
    G --> B
    L["两个页面的库位选择器"] --> LL["listLocations → locations"]
    LL --> SL[("StorageLocation 库位")]
```

**提交一次登记。** `record_inbound(actor, payload)` 在一个事务里检查操作权限、校验字段、依次锁定库位和物品，然后检查期初资格并创建一个批次。任一步失败都会回滚。同一库位的两个请求要依次检查，所以两人同时登记期初只会有一笔成功。

**重试同一笔。** 浏览器为一次登记生成 `request_id`（UUID），在当前标签页保存请求，得到服务端确认后清除。服务端把 UUID 编入唯一批次号，同时核对经办人、物品、库位、来源和数量。响应丢失时，刷新后点击「重试同一笔登记」，返回原批次。同一编号对应不同内容会返回冲突。两次实际到货应使用两个编号。

**查一件物品。** `stock_page` 先筛选并分页物品，再由 `get_items_with_stock` 汇总本页物品在每个库位的余额。同一组结果也用于计算总量。所有已登记来源都参与求和。无批次的物品在「全部库位」中显示零；指定库位时只返回该库位有批次的物品。停用库位的历史余额仍可查询，登记下拉框只列启用库位。

## 按文件对照代码

| 文件 | 入口与这次的变化 |
| --- | --- |
| [inventory/models.py](../backend/apps/inventory/models.py) | 扩展 `StockBatch` 的来源和登记人，放宽收货明细关联。`Item`、`StorageLocation`、`StockMovement` 沿用原模型。 |
| [0004_simple_inbound.py](../backend/apps/inventory/migrations/0004_simple_inbound.py) | 增量升级批次表，已有批次标为 `receipt`，保留来源明细和余额。新增登记权限和来源约束。 |
| [inventory/forms.py](../backend/apps/inventory/forms.py) | 新增 `InboundForm`、`StockFilterForm` 校验输入。`ItemForm.clean` 继续校验档案，后台表单区分旧台账字段。 |
| [inventory/services.py](../backend/apps/inventory/services.py) | 新增写入口 `record_inbound`，返回批次和“是否新建”。`InboundConflict` 表达重复期初、请求编号冲突。 |
| [inventory/selectors.py](../backend/apps/inventory/selectors.py) | 保留原有 `get_items_with_stock()` 按物品汇总的调用方法，扩展库位分组与筛选。新增 `stock_page` 组织分页结果。 |
| [inventory/views.py](../backend/apps/inventory/views.py) · [inventory/urls.py](../backend/apps/inventory/urls.py) | 新增 `inbound`、`stock`、`locations` 三个视图并注册 URL。旧 `items`、`serialize_item` 继续为查找档案和创建物品服务。 |
| [inventory/admin.py](../backend/apps/inventory/admin.py) | `ItemAdmin.get_queryset` 和 `stock_total` 让后台列表显示同一总在库量。`get_readonly_fields` 在发生采购或入库后锁定单位。`StockBatchAdmin` 增加来源筛选，批次、流水仍只读。 |
| [procurement/services.py](../backend/apps/procurement/services.py) | 原 `post_receipt` 创建批次时显式填写采购来源和登记人，继续写流水并更新收货状态。原 `approve_purchase_order`、`_require_permission` 和原后台审批、收货校验继续使用。 |
| [accounts/views.py](../backend/apps/accounts/views.py) | `user_data` 增加 `can_record_inbound`，让页面展示当前账号可做的操作。写服务仍独立检查权限。 |
| [api/inventory.js](../frontend/src/api/inventory.js) | 保留 `listItems`、`createItem`；新增 `recordInbound`、`listStock`、`listLocations`。 |
| [InboundView.vue](../frontend/src/views/InboundView.vue) | 新页面。`load` / `searchItems` 加载可选项，`submit` 发送或重试，`forgetRequest` 清理已处理的请求。 |
| [InventoryView.vue](../frontend/src/views/InventoryView.vue) · [ItemForm.vue](../frontend/src/components/ItemForm.vue) | 库存页 `load` 改读批次汇总，`loadLocations` 加载筛选项，`saved` 在新增档案后刷新。档案表单 `submit` 继续调 `createItem`，新档案的旧数量字段固定传零，实物通过入库页登记。 |
| [router/index.js](../frontend/src/router/index.js) · [App.vue](../frontend/src/App.vue) · [HomeView.vue](../frontend/src/views/HomeView.vue) | 主业务入口调整为「入库登记」「库存查询」。新增 `/inbound`，旧 `/receipts` 地址也能打开入库页。`/procurement`、`/assistant` 的原占位路由和组件仍保留。 |
| [test_inbound.py](../backend/apps/inventory/test_inbound.py) | 覆盖读写权限、数量与来源、期初截止、重复请求、采购和手工混合汇总、后台列表及真实 MySQL 并发。原采购事务用例继续运行。 |

## 批次字段与接口

| 字段 | 用途 |
| --- | --- |
| `source_type` | `opening` 为上线盘点，`direct` 为日常新增，`receipt` 为采购收货确认。网页入库只接受前两种。 |
| `item_id` / `location_id` | 外键，唯一定位哪种物品放在哪个库位。名称可以相同，调用方应使用 ID。 |
| `quantity` / `unit` | 当前批次余额与入库时的单位。手工新增须为 0.01～99999999.99，最多两位小数，单位取自档案。 |
| `registered_by` | 经办人外键，手工入库必填，由后端取当前用户。新采购批次也记录经办人，老采购可从原流水追溯。 |
| `receipt_line` | 采购来源必填且唯一；期初和后续入库留空。数据库检查来源与外键一致。 |
| `code` / `created_at` | 唯一内部编号与创建时间。手工编号复用 UUID，采购编号沿用既有规则。厂家批号、生产日期、有效期等仍供采购路径使用。 |

| 接口 | 输入与返回 |
| --- | --- |
| `GET /api/inventory/stock/` | 可选 `item_id`、`location_id`、`kind`、`q`（编号或名称）、`page`。分页以物品计，每页 20 个。读 `results[].stock_quantity` 和 `results[].locations[]` 的 `id/code/name/quantity`。数量以两位小数字符串返回。 |
| `GET /api/inventory/locations/` | 返回 `results`，包含 `id/code/name/is_active`。 |
| `POST /api/inventory/inbound/` | JSON 示例见下。沿用 Session 与 CSRF。新建返回 201，重复确认返回 200，均含 `batch_code`、`created`、`source_type`、`item_id`、`location_id`、`quantity`。字段错误 400，未登录 401，无权限 403，冲突 409。 |

```json
{"source_type":"direct","item_id":1,"location_id":2,"quantity":"2.00","request_id":"3aff91d9-cd09-4f5f-a6ad-603ac10050db"}
```

未来语音助手可以先按名称搜索候选物品和库位，确认 ID、单位与数量后用当前用户权限调用同一入库服务。一个已确认的语音指令固定一个请求编号。库存回答可以直接读取汇总接口。目前只有入库会改变余额；将来要对低库存或临期发出有效报警，还需确定阈值、消耗数据或有效期采集规则。

## 团队同步

拉取本次代码后，在仓库根目录启动开发 MySQL，执行增量迁移，再启动或重启前后端。

```powershell
.\.venv\Scripts\python.exe backend\manage.py migrate
.\.venv\Scripts\python.exe backend\manage.py showmigrations inventory
```

看到 `[X] 0004_simple_inbound` 即完成结构升级。到「库存查询」核对已有采购余额，再按实际库位进行期初盘点。操作记录见 [开发进度](11-development-status.md)，本次验收见 [验证记录](07-verification.md)。
