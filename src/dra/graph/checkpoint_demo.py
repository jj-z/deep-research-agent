"""M0 第 5 步：验证 Checkpoint 真的把状态写进了 PostgreSQL。

跑法（必须在项目根目录，`.env` 是相对启动目录读取的）：

    uv run python -m dra.graph.checkpoint_demo

要观察三件事：
1. `setup()` 之前库里没有 LangGraph 的表，之后多出三张（框架自带，禁止手改结构）；
2. 图每走完一个 super-step 就落一条 checkpoint，而不是只存最终结果；
3. 同一个 thread_id 能读回上次的状态；换一个 thread_id 就是全新任务，互不干扰。
"""

import psycopg
from langgraph.checkpoint.postgres import PostgresSaver
from uuid import uuid4

from dra.config import settings
from dra.graph.minimal import build_minimal_graph

# 每次运行用新的 thread_id：同一个 thread_id 的 checkpoint 会一直累积在同一条时间线上，
# 复用旧 id 会让"历史快照"里混进上一次运行的记录，看起来像 bug。真实任务里 id 就是任务 ID。
RUN_ID = uuid4().hex[:6]
THREAD_A = f"m0-demo-a-{RUN_ID}"
THREAD_B = f"m0-demo-b-{RUN_ID}"

# 图的初始状态。四个字段与 ResearchState 一一对应
INITIAL_STATE = {
    "question": "Checkpoint 如何做到断点续跑？",
    "draft": "",
    "rounds": 0,
    "verdict": "revise",
}


def list_public_tables() -> list[str]:
    """列出 public schema 下所有表名，用来对比 setup() 前后的差异。"""
    with psycopg.connect(str(settings.database_url)) as conn, conn.cursor() as cur:
        cur.execute(
            "select tablename from pg_tables where schemaname = 'public' order by tablename"
        )
        return [row[0] for row in cur.fetchall()]


def count_checkpoints() -> dict[str, int]:
    """按 thread_id 统计 checkpoint 条数，证明"每步一条"而不是"每条任务一条"。"""
    with psycopg.connect(str(settings.database_url)) as conn, conn.cursor() as cur:
        cur.execute(
            "select thread_id, count(*) from checkpoints group by thread_id order by thread_id"
        )
        return {thread_id: count for thread_id, count in cur.fetchall()}


def main() -> None:
    print("1) setup() 之前的表:", list_public_tables())
    # from_conn_string 是上下文管理器：退出 with 时自动关闭连接池。
    # 注意它是同步的；FastAPI 里要用 async 版本（AsyncPostgresSaver），M2 再说。
    with PostgresSaver.from_conn_string(str(settings.database_url)) as saver:
        # setup() 会建 checkpoints / checkpoint_writes / checkpoint_blobs 三张业务表，
        # 外加一张 checkpoint_migrations（记录建表脚本版本）。
        # 它是幂等的：表已存在就跳过，所以可以每次启动都调用。
        saver.setup()
        print("2) setup() 之后的表:", list_public_tables())

        app = build_minimal_graph(checkpointer=saver)

        # config 里的 thread_id 是"任务身份"：同一 id 的多次调用属于同一条时间线
        config_a = {"configurable": {"thread_id": THREAD_A}}
        app.invoke(INITIAL_STATE, config_a)

        snapshot = app.get_state(config_a)
        print("\n3) 线程 A 读回的状态:", snapshot.values)
        # next 为空元组表示图已经结束；若停在某个节点，这里会是 ('draft',)
        print("   线程 A 的 next:", snapshot.next or "（已结束）")

        history = list(app.get_state_history(config_a))
        print(f"   线程 A 的历史快照数: {len(history)}（启动 + 每步一条）")
        for index, snap in enumerate(reversed(history)):
            print(
                f"     #{index} next={snap.next or '结束'} "
                f"rounds={snap.values.get('rounds')} "
                f"checkpoint_id={snap.config['configurable']['checkpoint_id']}"
            )

        # 换一个 thread_id：同样的初始状态，但与 A 完全隔离
        config_b = {"configurable": {"thread_id": THREAD_B}}
        app.invoke(INITIAL_STATE, config_b)
        print("\n4) 线程 B 读回的状态:", app.get_state(config_b).values)

        # 断点续跑的最小形态：挑一个"停在 review 之前"的历史快照，从那里往后跑完。
        # 第一个参数传 None 的含义是"不注入新输入，只沿这条时间线继续"。
        # 真实场景里这里对应"服务崩了，重启后按 thread_id 找到最后一个 checkpoint 继续"。
        paused = next(snap for snap in history if snap.next and snap.next[0] == "review")
        print(f"\n5) 从 checkpoint {paused.config['configurable']['checkpoint_id']} 继续（停在 review 之前）")
        resumed = app.invoke(None, paused.config)
        print("   继续跑完后的状态:", resumed)

    print("\n6) checkpoints 表按 thread_id 统计:", count_checkpoints())


if __name__ == "__main__":
    main()
