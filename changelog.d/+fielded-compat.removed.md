The core no longer carries compatibility with firmware from before NodeScale; a product that needs it adds it back from its own pack through the pack contract's generic slots. Removed:

  - The `firia` module alias and the `firia_features` package (`import nodescale` and `nodescale_features` instead), and the gateway's reading of an application bundle that keeps its set modules in `lib/firia_features/` (API 17 and earlier).
  - The experimental `PackRegistration` fields `allocation_lock`, `firmware_fallbacks` and `fielded_core_names`, with the gateway's legacy positional `featureMask` table and its inference of a firmware update's phase from a node that reports no `fwMainSta`.
  - `shared/features_desc.py --nv-layout legacy` and `--no-feat-sets`.
  - The mock's firmware-dialect choice and its old-firmware mode.
  - The node verb `frx` and the core's `file_fetch` hook (`node_file_fetch_t`, `NODE_PROTO_FILENAME_MAX`): a node answers `frx` with 4.05 `"Unknown command"`.
  - A product's override of the firmware build's output names (`product_output_name_override`) and of the secure-build marker's prefix: the marker is always `NODESCALE-SECURE-PROFILE:`.
