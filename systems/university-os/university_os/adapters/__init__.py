"""Adapter 层 —— 把 University OS 的能力翻译成外部运行时能用的形状。

这一层**不拥有任何 Personal State**，也不做业务判断：它只做协议转换
（入参校验、清单导出、会话登记、结果包装），业务仍然全部走 `protocol/` 里的
service 与 tool registry。目前只有一个适配器：`agent`。
"""
