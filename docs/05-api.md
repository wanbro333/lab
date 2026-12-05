# 基础 API 约定

开发时前端只访问相对地址 `/api/...`，由 Vite 代理。所有路径保留末尾 `/`。请求正文为 JSON，文本 UTF-8，日期 `YYYY-MM-DD`，数量使用十进制字符串。

## 已实现接口

| 方法 | 路径 | 权限与结果 |
| --- | --- | --- |
| GET | `/api/health/` | 公开；连接数据库执行 SELECT 1，成功 200，数据库不可用 503 |
| GET | `/api/auth/csrf/` | 公开；设置 CSRF Cookie，返回 `csrfToken` |
| GET | `/api/auth/colleges/` | 公开，返回已启用学院的 `id` 和 `name` |
| GET | `/api/auth/colleges/<college_id>/research-groups/` | 公开，返回所选学院已启用的课题组。学院不存在或停用返回 404，无可选组返回空列表 |
| GET | `/api/auth/me/` | 返回当前登录状态，未登录也是 200 |
| POST | `/api/auth/login/` | 需要 CSRF。验证账号密码、学院和课题组归属，通过后建立 Session |
| POST | `/api/auth/logout/` | CSRF 必需；销毁当前 Session |
| GET | `/api/inventory/items/` | 需要登录；查询列表 |
| POST | `/api/inventory/items/` | 登录且 `is_staff`；新增物品，成功 201 |
| GET | `/api/inventory/stock/` | 登录，按物品汇总，支持库位筛选与分页 |
| GET | `/api/inventory/locations/` | 登录，返回库位与启用状态 |
| POST | `/api/inventory/inbound/` | `inventory.record_inbound`、CSRF；期初或后续入库，新建 201，重复确认 200 |

登录成员均可查询库存。`GET /api/inventory/items/` 的 `quantity` 是旧台账数量；读当前在库量应调用 `GET /api/inventory/stock/`，取 `stock_quantity`。简化入库的请求示例、筛选和重试规则见 [库存接口与批次字段](12-simple-inventory.md#批次字段与接口)。采购审批与收货单确认继续通过 Admin 调用采购服务。

## 登录及 Cookie

1. 打开登录页时请求学院列表。返回形如 `{"results":[{"id":2,"name":"智能科学与技术学院"}]}`。
2. 选中学院后，清空旧的课题组选项，再用选中的学院 ID 请求组列表。例如 `GET /api/auth/colleges/2/research-groups/` 返回 `{"results":[{"id":2,"name":"课题组一"}]}`。各环境的 ID 由数据库生成。
3. 同源请求 `GET /api/auth/csrf/`，将返回的 `csrfToken` 放进 `X-CSRFToken`，连同 Cookie 提交 `POST /api/auth/login/`。两个 ID 使用选项返回的 JSON 整数。示例请求如下。

```json
{"username":"你的账号","password":"你的密码","college_id":2,"research_group_id":2}
```

缺少选项或 ID 类型错误返回 400。密码错误、所选归属不匹配或账号、课题组、学院已停用，统一返回 401。缺少有效 CSRF 返回 403。成功后，浏览器保存会话 Cookie。`GET /api/auth/me/` 和登录成功使用同一响应结构。

```json
{"authenticated":true,"user":{"username":"zhangsan","display_name":"张三","college":{"id":2,"name":"智能科学与技术学院"},"research_group":{"id":2,"name":"课题组一"},"is_staff":false,"can_record_inbound":false}}
```

未登录返回 `{"authenticated": false, "user": null}`。所有写请求携带 `X-CSRFToken` 与同源 Cookie；登录会轮换 CSRF token，所以客户端在每次写操作前重新获取。项目已在 `api/client.js` 封装，不在业务组件里重复实现。

## 物品查询

可选参数：`kind=equipment|material`、`q=关键词`、`page=正整数`。类型为空表示全部；搜索名称／编号／位置；每页固定 20 条，超出末页返回空列表，不回退到第一页。

```json
{
  "count": 1,
  "page": 1,
  "page_size": 20,
  "results": [{
    "id": 1, "code": "EQ-001", "name": "示波器", "kind": "equipment",
    "specification": "100 MHz", "unit": "台", "quantity": "2.00",
    "location": "A101", "expires_on": null
  }]
}
```

## 新增物品

```json
{
  "code": "MT-001", "name": "实验用线", "kind": "material",
  "specification": "20 cm", "unit": "根", "quantity": "12.50",
  "location": "A102 / 材料柜", "expires_on": null
}
```

必填：code、name、kind、unit、quantity。quantity 范围为 0 至 99999999.99，最多两位小数。code 唯一；器材不允许设置 expires_on。成功返回创建后的完整对象，包含 id。

## 错误处理

| 状态 | 含义 |
| --- | --- |
| 400 | JSON、字段或查询参数不合法 |
| 401 | 未登录／登录凭据不正确 |
| 403 | 没有写入权限或 CSRF 失败 |
| 409 | 重复期初、入库请求编号与内容冲突，或并发新增档案编号冲突 |
| 405 | 方法不支持；由 Django 返回，前端需容忍非 JSON 错误体 |
| 503 | 健康检查发现数据库不可用 |

字段错误示例：

```json
{"message":"请检查输入内容。","errors":{"quantity":[{"message":"确保该值大于或等于0。","code":"min_value"}]}}
```

不要依赖错误中文的精确字面值判断逻辑；按 HTTP 状态和字段错误码处理。基础版尚未提供统一业务错误码、登录限流和版本化 `/api/v1/`；涉及公开部署或接口升级时统一设计。
