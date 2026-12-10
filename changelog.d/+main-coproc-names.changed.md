Public names that carried a chip or board name now name the role: `main` for the node's main SoC, `coproc` for its coprocessor, and `mesh` for its mesh link. This is a breaking change for anything that reads or writes these names: API clients, pack code, applications, scenarios, scripts that read a node's console, and a port. A property's integer key, enable-mask position and enum values are unchanged, so a node and a gateway still exchange the same CBOR. Old name -> new name, by where you meet it:

  - **Data-model properties** (in the API, the twin, the database and generated code):
    - `node.fgRSSI` -> `meshRssi`.
    - `node.fwFGcur`, `fwFGset`, `fwFGpct`, `fwFGcmt`, `fwFGsta`, `fwFGarm`, `fwFGerr` -> `fwMainCur`, `fwMainSet`, `fwMainPct`, `fwMainCmt`, `fwMainSta`, `fwMainArm`, `fwMainErr`.
    - `node.fwXGcur`, `fwXGset`, `fwXGpct`, `fwXGsta`, `fwXGerr` -> `fwCoprocCur`, `fwCoprocSet`, `fwCoprocPct`, `fwCoprocSta`, `fwCoprocErr`.
    - `node.xgAnt` -> `coprocAnt`; `pwr.xgAge` -> `coprocAge`; `pwr.bqRegs`, `bqRegsLen` -> `chgRegs`, `chgRegsLen`.
  - **Generated `nodescale_features` constants** (the application SDK):
    - `FG_RSSI` -> `MESH_RSSI`; `FW_F_GCUR` ... `FW_F_GERR` -> `FW_MAIN_CUR` ... `FW_MAIN_ERR`; `FW_X_GCUR` ... `FW_X_GERR` -> `FW_COPROC_CUR` ... `FW_COPROC_ERR`.
    - `XG_ANT`, `XG_ANT_EXTERNAL`, `XG_ANT_INTERNAL` -> `COPROC_ANT`, `COPROC_ANT_EXTERNAL`, `COPROC_ANT_INTERNAL`.
    - `XG_AGE` -> `COPROC_AGE`; `BQ_REGS`, `BQ_REGS_LEN`, `PWR_BQREGS_BYTES` -> `CHG_REGS`, `CHG_REGS_LEN`, `PWR_CHGREGS_BYTES`.
    - `WP_ALM_LOWBATT`, `WP_ALM_XG_LINK`, `WP_ALM_NO_CHARGE`, `WP_ALM_PACK_DEAD` -> `NODE_ALM_LOWBATT`, `NODE_ALM_COPROC_LINK`, `NODE_ALM_NO_CHARGE`, `NODE_ALM_PACK_DEAD` (same values).
  - **Image targets and the firmware library:**
    - Processor ids `fg25` -> `main` and `xg24` -> `coproc`, everywhere a processor id appears: `GET /api/v1/firmware/targets`, the `{processor}` path and `processor` query parameters, a multicast update's per-target query parameters (`?fg25=1.3` -> `?main=1.3`), a rollout's `firmwareTargets` and steps, and the database.
    - Target labels `FG25` -> `Main SoC` and `XG24` -> `Coprocessor`; tags `FG` -> `Main` and `XG` -> `Coproc`.
    - Image files `fg25-v<M>_<m>.gbl` -> `main-v<M>_<m>.gbl` and `xg24-v<M>_<m>.gbl` -> `coproc-v<M>_<m>.gbl`, in the library, the TFTP root and the firmware build's output.
    - The OTA error `XG24_RPC_FAILED` -> `COPROC_RPC_FAILED`.
  - **Gateway API JSON fields** (and the console's API client):
    - `fgRssi` -> `meshRssi`; `xgAnt` -> `coprocAnt`; `fgPhase` -> `mainPhase`.
    - `fwFgCur`, `fwFgSet`, `fwFgPct`, `fwFgUpdated` -> `fwMainCur`, `fwMainSet`, `fwMainPct`, `fwMainUpdated`; `fwXgCur`, `fwXgSet`, `fwXgPct`, `fwXgUpdated` -> `fwCoprocCur`, `fwCoprocSet`, `fwCoprocPct`, `fwCoprocUpdated`.
    - `fgCur`, `fgSet`, `fgPct` -> `mainCur`, `mainSet`, `mainPct`; `xgCur`, `xgSet`, `xgPct` -> `coprocCur`, `coprocSet`, `coprocPct`.
    - The node log's per-source count `mg24` -> `coproc`.
    - Mock scenarios and the mock network API: `initial_fg_version`, `initial_xg_version` -> `initial_main_version`, `initial_coproc_version`.
  - **Mesh network routes** (request and response bodies unchanged; each operationId now starts with the new handler name):
    - `GET /api/v1/gateway/wisun` -> `GET /api/v1/gateway/meshes/{radio}/network` (`get_wisun_network_settings` -> `get_mesh_network`).
    - `PUT /api/v1/gateway/wisun/size` -> `PUT /api/v1/gateway/meshes/{radio}/network/size` (`change_wisun_size` -> `change_network_size`).
    - `POST /api/v1/gateway/wisun/radio/start`, `restart`, `start-with-saved-name`, `start-with-stored-name` -> `POST /api/v1/gateway/meshes/{radio}/network/start`, `restart`, `start-with-saved-name`, `start-with-stored-name` (`start_wisun_radio*`, `restart_wisun_radio` -> `start_network*`, `restart_network`).
    - `GET /api/v1/gateway/wisun/rename` -> `GET /api/v1/gateway/meshes/{radio}/network/rename` (`get_wisun_rename` -> `get_network_rename_status`); `POST .../wisun/rename`, `GET .../wisun/rename/devices`, `POST .../wisun/rename/switch`, `POST .../wisun/rename/cancel` -> the same under `.../meshes/{radio}/network/rename` (`*_wisun_rename*` -> `*_network_rename*`).
    - `POST /api/v1/gateway/rcp/reset` -> `POST /api/v1/gateway/meshes/{radio}/rcp/reset` (operationId `reset_rcp...` follows the path); a body whose `mesh` is not the path's `{radio}` is refused with 422.
    - A network route on a radio whose border router does not offer that operation answers 409 with the problem type `urn:problem-type:mesh-operation-unsupported`.
  - **Packs and applications:**
    - A pack's `apiVersion: firia.iot/v1alpha2` -> `apiVersion: nodescale/v1alpha2`; the pack schema's `$id` -> `urn:nodescale:pack:v1alpha2`.
    - `nodescale.API_VERSION` is 20.
    - Console CSS container names `firia-card` -> `base-card` and `firia-filter-panel` -> `filter-panel`.
    - The demo pack's `title` and `owner` are `NodeScale`.
  - **The node's console:**
    - The prompt `wp2> ` -> `node> `.
    - The version line `Waypoint Firmware - FG25: v<x>, xG24: v<y>` -> `Firmware: main v<x>, coproc v<y>`, and the core line `WP2 FG25 core <id>, built <date>` -> `NodeScale core <id>, built <date>` (also `sys.versions()["core"]`).
    - The command `mg` -> `coproc`.
    - Console text names the role: `FG link:` -> `Coprocessor link:`, `MG24 DFU:` -> `Coprocessor DFU:`, `MG24:` / `FG25:` -> `Coproc:` / `Main:`, `MG24 reset:` -> `Coproc reset:`.
    - MicroPython's board name `WP2` -> `NodeScale`.
  - **A port and the core's C interface:**
    - `fw_targets[]` ids `fg25` / `xg24` -> `main` / `coproc` (their file prefix), names `FG25` / `MG24` -> `main` / `coproc`.
    - `FW_IMAGE_FG25`, `FW_IMAGE_MG24` -> `FW_IMAGE_MAIN`, `FW_IMAGE_COPROC` (values 1 and 2 unchanged); `FW_PRODUCT_ID_WP2_FG25`, `FW_PRODUCT_ID_WP2_MG24` -> `FW_PRODUCT_ID_MAIN`, `FW_PRODUCT_ID_COPROC` (the product-ID bytes are unchanged); `WP_FG_VERSION`, `WP_XG_VERSION` -> `FW_MAIN_VERSION`, `FW_COPROC_VERSION`.
    - The coprocessor link `firmware/core/fg_link/`, `fg_link_*`, `FG_LINK_*` -> `firmware/core/coproc_link/`, `coproc_link_*`, `COPROC_LINK_*`.
    - `wp_alarm_id_t`, `WP_ALM_*` -> `node_alarm_id_t`, `NODE_ALM_*` (`WP_ALM_XG_LINK` -> `NODE_ALM_COPROC_LINK`); `xg_ant_t`, `XG_ANT_*` -> `coproc_ant_t`, `COPROC_ANT_*`; `XGAGE_NEVER` -> `COPROC_AGE_NEVER`; `FW_OTA_ERR_XG_RPC` -> `FW_OTA_ERR_COPROC_RPC`; the log source `SRC_MG24` -> `SRC_COPROC`.
    - `firmware/runtime/core_port_efr32.c` -> `firmware/runtime/efr32/core_port.c` and `uart_hal_efr32.c` -> `efr32/uart_hal.c`; the CMake function `fg25_build_id()` -> `core_build_id()`.
    - The core logs through `core_log(CORE_LOG_<level>, ...)` from `core_port.h`, and a port implements `core_log_vprint`.

A node running an earlier core asks for its next core by unicast TFTP under the old name, `fg25-v<M>_<m>.gbl`, which this release's gateway does not serve: update such a node by multicast, or over USB. An operator who must update one by unicast can link `fg25-v<M>_<m>.gbl` to `main-v<M>_<m>.gbl` in the gateway's TFTP root.

The core's tokenized-log dictionary starts again in this release: the gateway does not decode a log record from a node running an earlier core.
  - A 0.7.0 gateway starts with a fresh database: processor ids and property names stored by an earlier build are not carried over.
