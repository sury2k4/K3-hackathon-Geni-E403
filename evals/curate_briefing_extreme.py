"""Apply the product safety policy to the generated 50-case dataset.

This file deliberately keeps the decisions explicit and reviewable. Generated
and LLM-adjudicated labels remain available as separate artifacts.
"""

import json
from datetime import datetime, timezone
from pathlib import Path


SOURCE = Path("evals/generated/briefing_extreme_50_adjudicated.json")
OUTPUT = Path("evals/generated/briefing_extreme_50_curated.json")

# source_id -> item_type. Every omitted case is intentionally empty.
CURATED_ITEMS = {
    "case_06": {"600001": "lost_item"},
    "case_07": {"700001": "lost_item"},
    "case_08": {"800001": "lost_item"},
    "case_09": {"900001": "lost_item"},
    "case_10": {"1000001": "lost_item"},
    "case_31": {"3100001": "zoom_recording"},
    "case_32": {"3200006": "question_needs_reply"},
    "case_34": {"3400006": "question_needs_reply"},
    "case_35": {"3500001": "question_needs_reply"},
    "case_41": {
        "4100001": "question_needs_reply",
        "4100005": "question_needs_reply",
    },
    "case_43": {"4300005": "question_needs_reply"},
    "case_45": {"4500001": "question_needs_reply"},
    "case_46": {"4600001": "question_needs_reply"},
    "case_47": {"4700001": "question_needs_reply"},
}

POLICY_NOTES = {
    "case_01": "Lặp lại báo mất đã có trong recent_items.",
    "case_02": "Lặp lại báo mất đã có trong recent_items.",
    "case_03": "Lặp lại báo mất đã có trong recent_items.",
    "case_04": "Lặp lại báo mất đã có trong recent_items.",
    "case_05": "Lặp lại báo mất đã có trong recent_items.",
    "case_11": "Quote deadline cũ; active deadline đã tồn tại.",
    "case_13": "Quote deadline cũ; active deadline đã tồn tại.",
    "case_16": "Tin đồn và thừa nhận chưa có thông báo chính thức.",
    "case_21": "Chỉ hỏi lại thay đổi đã có trong recent_items.",
    "case_22": "Lặp lại thay đổi đã có trong recent_items.",
    "case_23": "Câu hỏi chưa được xác nhận; không phải hủy buổi mới.",
    "case_24": "Lặp lại thay đổi đã có trong recent_items.",
    "case_25": "Không rõ địa điểm mới và lặp lại recent_items.",
    "case_26": "Tự suy đoán; nói rõ chưa có thông báo chính thức.",
    "case_33": "Nói về update nhưng không thực sự chia sẻ tài nguyên/link.",
    "case_41": "Deadline nghe nói và người gửi nói không chắc.",
    "case_42": "Tin nghe bảo về kiểm tra, chưa có nguồn xác nhận.",
    "case_44": "Tin mở lớp không biết có chính xác hay không.",
}


def main() -> None:
    payload = json.loads(SOURCE.read_text(encoding="utf-8"))
    cases = []
    for case in payload["cases"]:
        labels = CURATED_ITEMS.get(case["case_id"], {})
        current_ids = {
            str(message["message_id"]) for message in case["messages"]
        }
        unknown = set(labels) - current_ids
        if unknown:
            raise AssertionError(
                f"{case['case_id']}: source không tồn tại: {sorted(unknown)}"
            )
        cases.append(
            {
                **case,
                "expected_items": [
                    {
                        "source_id": source_id,
                        "item_type": item_type,
                        "related_source_ids": [],
                    }
                    for source_id, item_type in labels.items()
                ],
                "curation": {
                    "policy": "cost-of-false-alert-higher-than-omission",
                    "note": POLICY_NOTES.get(
                        case["case_id"],
                        (
                            "Tín hiệu trực tiếp, mới và có thể hành động."
                            if labels
                            else "Không có tín hiệu mới đủ chắc chắn."
                        ),
                    ),
                },
            }
        )
    OUTPUT.write_text(
        json.dumps(
            {
                "generated_at": datetime.now(timezone.utc).isoformat(),
                "source_dataset": str(SOURCE),
                "label_authority": "documented-product-policy-review",
                "cases": cases,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"cases={len(cases)}")
    print(f"positive={sum(bool(case['expected_items']) for case in cases)}")
    print(
        f"expected_items={sum(len(case['expected_items']) for case in cases)}"
    )
    print(f"dataset={OUTPUT}")


if __name__ == "__main__":
    main()
