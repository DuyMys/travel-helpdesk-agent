"""Bộ phát hiện lặp (dựa trên s1_04_stop_conditions.py).

Ba tín hiệu theo slide "Ba tín hiệu phát hiện lặp":
1. Trùng action: cùng (tool, args) xuất hiện lại trong cửa sổ vài vòng.
2. Trùng observation: tham số khác nhau nhưng kết quả giống hệt.
3. Không tiến triển: số observation mới (chưa từng thấy) đứng yên qua N lần gọi tool.

Mọi thứ ở đây do code đếm, không hỏi model "có đang lặp không".
"""
from __future__ import annotations

import json
from collections import deque


def _key(obj) -> str:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, default=str)


class LoopDetector:
    def __init__(self, max_same_action: int = 3, max_same_observation: int = 3,
                 max_no_progress: int = 4, window: int = 6):
        self.max_same_action = max_same_action
        self.max_same_observation = max_same_observation
        self.max_no_progress = max_no_progress
        self.actions: deque[str] = deque(maxlen=window)
        self.observations: deque[str] = deque(maxlen=window)
        self.seen_observations: set[str] = set()
        self.calls_without_new_info = 0

    def check_action(self, tool: str, args) -> str | None:
        """Gọi TRƯỚC khi chạy tool. Trả lý do dừng nếu đây là lần lặp thứ max_same_action."""
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except json.JSONDecodeError:
                pass
        key = _key([tool, args])
        self.actions.append(key)
        count = self.actions.count(key)
        if count >= self.max_same_action:
            return f"trùng action: {tool}({_key(args)}) lần thứ {count}"
        return None

    def check_observation(self, observation) -> str | None:
        """Gọi SAU khi chạy tool, với kết quả tool."""
        key = _key(observation)
        self.observations.append(key)
        if key in self.seen_observations:
            self.calls_without_new_info += 1
        else:
            self.seen_observations.add(key)
            self.calls_without_new_info = 0
        if self.observations.count(key) >= self.max_same_observation:
            return f"trùng observation {self.observations.count(key)} lần trong {self.observations.maxlen} lần gọi gần nhất"
        if self.calls_without_new_info >= self.max_no_progress:
            return f"không tiến triển: {self.calls_without_new_info} lần gọi tool không có thông tin mới"
        return None
