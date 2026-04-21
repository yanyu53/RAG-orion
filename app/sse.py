"""SSE 响应头：减少反向代理/浏览器对小块的缓冲，便于思考过程实时展示。"""

SSE_STREAM_HEADERS = {
    "Cache-Control": "no-cache, no-transform",
    "Connection": "keep-alive",
    "X-Accel-Buffering": "no",
}
