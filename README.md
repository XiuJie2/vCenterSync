# vCenter Sync（NetBox 插件）

把 VMware vCenter 的叢集、ESXi 主機、VM、網卡、IP 同步到 NetBox。

同步邏輯沿用 [netbox-sync](https://github.com/bb-Ricardo/netbox-sync) v1.8.1（MIT 授權），程式碼放在
`vcenter_sync_plugin/engine/`。插件負責：

- 在 NetBox 網頁上管理 vCenter 連線（密碼加密存放）與同步設定
- 手動同步、試跑（只比對不寫入）、排程同步
- 每次同步的紀錄、即時 log、新增 / 更新 / 刪除 / 錯誤統計
- 同步失敗或有錯誤時發 Telegram 通知
- REST API：`/api/plugins/vcenter-sync/servers/`、`/api/plugins/vcenter-sync/jobs/`、
  `POST /api/plugins/vcenter-sync/jobs/trigger/`（`{"dry_run": true}` 為試跑）

## 運作方式

每次同步由 NetBox 的 RQ worker 啟動一個獨立的 Python 程序執行 netbox-sync，設定全部用 `NBS_*` 環境變數
傳入，帳號密碼不會寫進檔案，log 中出現的密碼與 token 會被遮蔽。

**所有啟用的 vCenter 會在同一次同步中一起處理**：netbox-sync 會把「這次沒看到」的物件標記為 Orphaned，
分開同步會互相誤標。因此排程是全域設定（Dashboard 的「同步狀態」或 Settings 都能改），而不是每台 vCenter 各自設定。

netbox-sync 透過 NetBox REST API 寫入，所以 Settings 要填 NetBox API 位址與有寫入權限的 token。

## 對 netbox-sync 的修改

都以 `vcenter_sync_plugin:` 註解標示，並由插件設定控制：

| 設定 | 位置 | 說明 |
|---|---|---|
| 同步標籤 | Settings | 取代原本固定的 `NetBox-synced` |
| CPU 核心數存成整數 | Settings | `host_cpu_cores` 自訂欄位是整數時使用 |
| 預設 Site | vCenter Server | 取代自動建立的 `vCenter: <名稱>` site |
| 主機名稱範本 | vCenter Server | 以 IP 加入 vCenter 的主機改名，例如 `esxi{last_octet}` |
| 主機角色 | vCenter Server | 轉成 `host_role_relation = .* = <角色>` |

另外，插件不使用 netbox-sync 的 `Source: <名稱>` 來源標籤（不建立、不加到物件上），只靠同步標籤辨識物件。

也修正了 netbox-sync 讀取環境變數的問題：多個來源時設定會互相混入，名稱以 `_name` 結尾的選項
（例如 `strip_host_domain_name`）會被誤當成另一個來源。

其他 netbox-sync 來源選項可在 vCenter Server 的「其他選項」逐行填寫 `選項 = 值`。

## 安裝

```bash
/opt/netbox/venv/bin/pip install -e /opt/netbox-vcenter-sync-plugin   # 會一併安裝 pyvmomi、aiodns
```

`configuration.py`：

```python
PLUGINS = [..., "vcenter_sync_plugin"]
```

```bash
cd /opt/netbox/netbox && /opt/netbox/venv/bin/python manage.py migrate vcenter_sync_plugin
mkdir -p /var/lib/netbox-vcenter-sync/cache && chown -R netbox:netbox /var/lib/netbox-vcenter-sync
systemctl restart netbox netbox-rq
```

排程（cron，每 15 分鐘檢查一次是否到期，並刪除超過保留天數的紀錄）：

```
*/15 * * * * cd /opt/netbox/netbox && /opt/netbox/venv/bin/python manage.py run_vcenter_scheduled_syncs >> /var/log/netbox-vcenter-sync.log 2>&1
```

## 開發

```bash
pip install -e '.[dev]' && pytest && ruff check .
```

升級 netbox-sync 時，把新版的 `module/` 與 `netbox-sync.py` 放進 `engine/`，再把標示
`vcenter_sync_plugin:` 的修改重新套用。
