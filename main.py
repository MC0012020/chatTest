"""Run: python main.py. No third-party packages required."""
import os
from getpass import getpass
from agent import Agent
from llm import LLM
from api_config import SearchConfig


def trace(name, result):
    if result.get("state") == "started":
        print(f"[工具] {name} -> 执行中")
        return
    print(f"[工具] {name} -> {'成功' if result.get('ok') else '失败'}")


def main():
    key = os.environ.get("DEEPSEEK_API_KEY", "").strip()
    if not key:
        key = getpass("DeepSeek API Key（隐藏输入，不保存）: ").strip()
    try:
        llm = LLM(key, os.environ.get("DEEPSEEK_MODEL", "deepseek-flash"))
    except ValueError as exc:
        print(exc)
        return
    search_key = getpass("外部搜索 API Key（留空关闭）: ").strip()
    agent = Agent(llm, trace=trace, search_config=SearchConfig(api_key=search_key))
    print("chatTest 0.9 | " + llm.model)
    print("本地时间、流量、程序名及采集状态可能按需发送给 DeepSeek；不读取文件路径、连接地址或密钥作为工具结果。")
    print("输入 /reset 清空上下文；/exit 退出。")
    while True:
        try:
            question = input("\n你：").strip()
            if not question:
                continue
            if question == "/exit":
                break
            if question == "/reset":
                agent.reset()
                print("已清空会话")
                continue
            print("Agent：" + agent.ask(question))
        except (EOFError, KeyboardInterrupt):
            break
        except (RuntimeError, ValueError) as exc:
            print("错误：" + str(exc))


if __name__ == "__main__":
    main()
