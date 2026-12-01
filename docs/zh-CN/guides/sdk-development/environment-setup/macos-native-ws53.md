# Apple Silicon 上编译和打包 WS53
在配好 FBB 的终端设置 `FBB_SDK_DIR` 为本分支的 `src`，`WS53_HCC_ROOT` 为本机 hispark/gcc 产出的 `cc_riscv32_musl` 目录。课程使用 FBB 1.3.0、GCC 7.3.0 和 OpenSSL 3。执行 `fbb build ws53_liteos_app`，编译器路径见应用输出下的 CMakeCache.txt。使用该工具链的普通整数 ABI 版本。

macOS 原生签名器参考 [WS63 实现](https://github.com/sanchuanhehe/fbb_ws63/tree/df4c5958c5058dde4095efc685fb662b04ee6e71)。WS53 参数和引导配置在 SignSuite=4 时可携带 IV；镜像正文保持原样，头部保存配置的元数据。默认应用、flashboot、SSB 和参数镜像有 Linux 厂商工具生成的摘要回归向量。模式 1 生成根公钥区；默认应用的模式 0、SignSuite=4 是摘要封装，不能据此宣称量产安全启动已经验收。

根公钥配置需要 `sign_config/root_pubk.cfg` 指定的密钥。在独立的教学 SDK 工作副本中使用专用开发密钥，勿将密钥加入版本库。macOS 上缺失密钥或不支持的配置会使签名步骤失败。`WS53_OPENSSL` 可指定 OpenSSL 可执行文件。开发包位于 `output/ws53/fwpkg/pack_all_core/ws53_liteos_app/`。Windows 和 Linux 延用原厂签名器。
