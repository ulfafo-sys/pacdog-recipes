export ROCM_PATH=/opt/rocm
case ":$PATH:" in
    *:/opt/rocm/bin:*) ;;
    *) export PATH="${PATH:+$PATH:}/opt/rocm/bin" ;;
esac
