from __future__ import annotations

import json
import os
from typing import Any

import httpx
import streamlit as st

API_BASE_URL = os.getenv("API_BASE_URL", "http://localhost:8000").rstrip("/")

st.set_page_config(
    page_title="Tunisian Invoice Extractor & Review",
    layout="wide",
)
st.title("Bilingual (Arabic/French) Tunisian Invoice Extractor")


def _api_get(path: str) -> httpx.Response:
    return httpx.get(f"{API_BASE_URL}{path}", timeout=30.0)


def _render_validation_banners(reasons: list[str], flags: list[dict[str, Any]]) -> None:
    if reasons:
        st.warning("**Review Reasons:**\n" + "\n".join(f"- {r}" for r in reasons))
    if flags:
        flag_lines = [
            f"- `[{f['code']}]` (`{f['field']}`): {f['message']}" for f in flags
        ]
        st.error("**Deterministic Validation Flags:**\n" + "\n".join(flag_lines))


tab_extract, tab_review = st.tabs(["Extract Invoice", "Review Queue (NEEDS_REVIEW)"])

with tab_extract:
    st.subheader("Run Extraction Pipeline")
    uploaded_file = st.file_uploader(
        "Upload a Tunisian invoice image (PNG / JPG / JPEG)",
        type=["png", "jpg", "jpeg"],
    )
    pipeline = st.radio(
        "Extraction Pipeline",
        options=["ocr_llm", "vlm"],
        horizontal=True,
        help="ocr_llm = PaddleOCR (ar+fr) -> qwen2.5:3b | vlm = Direct qwen2.5vl:3b",
    )

    if st.button("Extract Invoice", type="primary", disabled=uploaded_file is None):
        assert uploaded_file is not None
        with st.spinner(f"Running `{pipeline}` extraction..."):
            try:
                resp = httpx.post(
                    f"{API_BASE_URL}/extract",
                    params={"pipeline": pipeline},
                    files={
                        "file": (
                            uploaded_file.name,
                            uploaded_file.getvalue(),
                            uploaded_file.type or "image/png",
                        )
                    },
                    timeout=240.0,
                )
            except httpx.HTTPError as exc:
                st.error(f"Request failed: {exc}")
                resp = None

        if resp is not None:
            if resp.status_code != 200:
                st.error(f"API error ({resp.status_code}): {resp.text}")
            else:
                payload = resp.json()
                status = payload["status"]
                if status == "AUTO_APPROVED":
                    st.success(f"Status: `{status}` (Job `{payload['job_id']}`)")
                else:
                    st.warning(f"Status: `{status}` (Job `{payload['job_id']}`)")

                c1, c2, c3 = st.columns(3)
                c1.metric("Pipeline", payload["pipeline_name"])
                c2.metric("Confidence", f"{payload['confidence']:.2f}")
                c3.metric("Latency", f"{payload['latency_ms'] / 1000.0:.2f} s")

                _render_validation_banners(
                    payload.get("review_reasons", []),
                    payload.get("validation_flags", []),
                )

                col_img, col_json = st.columns(2)
                with col_img:
                    st.image(uploaded_file.getvalue(), caption=uploaded_file.name, use_container_width=True)
                with col_json:
                    if payload.get("data") is not None:
                        st.json(payload["data"])
                    else:
                        st.error("Schema validation failed; raw model output shown below.")
                        st.write(payload.get("raw_output"))

with tab_review:
    header_col, btn_col = st.columns([4, 1])
    header_col.subheader("Pending Human Review Queue")
    if btn_col.button("Refresh Queue"):
        st.rerun()

    try:
        reviews_resp = _api_get("/reviews")
        reviews_resp.raise_for_status()
        pending_jobs: list[dict[str, Any]] = reviews_resp.json()
    except httpx.HTTPError as exc:
        st.error(f"Failed to load review queue from `{API_BASE_URL}`: {exc}")
        pending_jobs = []

    if not pending_jobs:
        st.info("No pending invoices with status `NEEDS_REVIEW`.")
    else:
        labels = {
            f"{item['filename']} | {item['pipeline_name']} | conf={item['confidence']:.2f} | {item['job_id'][:8]}": item
            for item in pending_jobs
        }
        selected_label = st.selectbox("Select pending job", options=list(labels.keys()))
        job = labels[selected_label]

        _render_validation_banners(
            job.get("review_reasons", []),
            job.get("validation_flags", []),
        )

        col_left, col_right = st.columns(2)
        with col_left:
            st.caption(f"Job ID: `{job['job_id']}` • Created: `{job['created_at']}`")
            try:
                img_resp = _api_get(job["image_path"])
                img_resp.raise_for_status()
                st.image(img_resp.content, caption=job["filename"], use_container_width=True)
            except httpx.HTTPError as exc:
                st.error(f"Could not load invoice image ({job['image_path']}): {exc}")

        with col_right:
            initial_json = json.dumps(job.get("data") or {}, indent=2, ensure_ascii=False)
            edited_text = st.text_area(
                "Edit Invoice JSON (must match InvoiceData schema)",
                value=initial_json,
                height=460,
                key=f"json_editor_{job['job_id']}",
            )
            if st.button("Approve & Save", type="primary", key=f"approve_{job['job_id']}"):
                try:
                    parsed_data = json.loads(edited_text)
                except json.JSONDecodeError as exc:
                    st.error(f"Invalid JSON syntax: {exc}")
                else:
                    try:
                        resolve_resp = httpx.post(
                            f"{API_BASE_URL}/reviews/{job['job_id']}/resolve",
                            json={"data": parsed_data},
                            timeout=30.0,
                        )
                    except httpx.HTTPError as exc:
                        st.error(f"Failed to submit review: {exc}")
                    else:
                        if resolve_resp.status_code == 200:
                            st.success(f"Job `{job['job_id']}` approved and saved!")
                            st.rerun()
                        else:
                            st.error(
                                f"Validation/API error ({resolve_resp.status_code}): "
                                f"{resolve_resp.text}"
                            )
