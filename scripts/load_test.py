"""并发压力测试脚本：验证核心读接口、限流和可选问答链路的吞吐与延迟分位。"""

import argparse
import asyncio
import math
import time
from collections import Counter

import httpx
from demo_env import credential


def percentile(sorted_values: list[float], ratio: float) -> float:
    if not sorted_values:
        return 0.0
    idx = max(0, min(len(sorted_values) - 1, math.ceil(ratio * len(sorted_values)) - 1))
    return sorted_values[idx]


async def run_load_test(
    base_url: str,
    username: str,
    password: str,
    concurrency: int,
    total_requests: int,
    with_chat: bool,
) -> None:
    limits = httpx.Limits(
        max_connections=max(concurrency * 2, 20),
        max_keepalive_connections=max(concurrency, 10),
    )
    async with httpx.AsyncClient(
        base_url=base_url, timeout=30.0, limits=limits, trust_env=False
    ) as client:
        login_res = await client.post(
            "auth/login", json={"username": username, "password": password}
        )
        login_res.raise_for_status()
        token = login_res.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}", "X-KB-ID": "1"}

        endpoints = [
            "health/db",
            "libraries",
            "documents",
            "knowledge/facts",
            "ops/overview",
        ]
        sem = asyncio.Semaphore(concurrency)
        latencies: list[float] = []
        statuses: Counter[int] = Counter()
        errors: list[str] = []

        async def worker(idx: int) -> None:
            path = endpoints[idx % len(endpoints)]
            async with sem:
                t0 = time.perf_counter()
                try:
                    res = await client.get(path, headers=headers)
                    statuses[res.status_code] += 1
                    if not res.is_success:
                        errors.append(f"{path} -> HTTP {res.status_code}")
                except Exception as exc:
                    statuses[0] += 1
                    errors.append(f"{path} -> {type(exc).__name__}: {exc}")
                finally:
                    latencies.append((time.perf_counter() - t0) * 1000.0)

        started = time.perf_counter()
        await asyncio.gather(*(worker(i) for i in range(total_requests)))
        elapsed = time.perf_counter() - started

        latencies.sort()
        qps = total_requests / elapsed if elapsed > 0 else 0.0
        print(
            f"[只读并发压测] 请求数={total_requests} 并发={concurrency} "
            f"总耗时={elapsed:.2f}s QPS={qps:.1f}"
        )
        print(
            f"  延迟(ms): P50={percentile(latencies, 0.50):.1f} "
            f"P95={percentile(latencies, 0.95):.1f} "
            f"P99={percentile(latencies, 0.99):.1f} "
            f"Max={latencies[-1] if latencies else 0:.1f}"
        )
        print(f"  状态码分布: {dict(statuses)}")
        if errors:
            raise AssertionError(f"压测出现服务端异常: {errors[:5]}")

        if with_chat:
            conv = await client.post(
                "conversations", headers=headers, json={"title": "压测临时会话"}
            )
            conv.raise_for_status()
            conv_id = conv.json()["id"]
            try:
                chat_latencies: list[float] = []
                chat_statuses: Counter[int] = Counter()

                async def ask_once() -> None:
                    t0 = time.perf_counter()
                    res = await client.post(
                        f"conversations/{conv_id}/chat",
                        headers=headers,
                        json={
                            "question": "会议室预约时间最长是多久？",
                            "mode": "hybrid",
                        },
                    )
                    res.raise_for_status()
                    if (
                        "event: error" in res.text
                        or "event: message_end" not in res.text
                    ):
                        raise AssertionError("未收到完整 SSE 回答")
                    chat_statuses[res.status_code] += 1
                    chat_latencies.append((time.perf_counter() - t0) * 1000.0)

                await asyncio.gather(*(ask_once() for _ in range(min(concurrency, 4))))
                chat_latencies.sort()
                print(
                    f"[问答并发压测] 样本={len(chat_latencies)} 状态={dict(chat_statuses)} "
                    f"P50={percentile(chat_latencies, 0.50):.1f}ms "
                    f"P95={percentile(chat_latencies, 0.95):.1f}ms"
                )
            finally:
                await client.delete(f"conversations/{conv_id}", headers=headers)


def main() -> None:
    parser = argparse.ArgumentParser(description="RAG 知识库并发压测")
    parser.add_argument("--base-url", default="http://127.0.0.1:8100/api/")
    parser.add_argument("--username", default="admin")
    parser.add_argument("--password", default=None)
    parser.add_argument("--concurrency", type=int, default=12)
    parser.add_argument("--requests", type=int, default=120)
    parser.add_argument("--with-chat", action="store_true")
    args = parser.parse_args()
    asyncio.run(
        run_load_test(
            args.base_url,
            args.username,
            args.password or credential(),
            args.concurrency,
            args.requests,
            args.with_chat,
        )
    )


if __name__ == "__main__":
    main()
