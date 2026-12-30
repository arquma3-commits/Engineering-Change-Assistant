"""Engineering Change Assistant: one page with request box, matches, affected parts and summary.

    streamlit run app.py
"""
import os

import anthropic
import streamlit as st
from dotenv import load_dotenv

from eca.bom import Bom
from eca.search import EmbeddingSearch, KeywordSearch, load_change_requests
from eca.summary import SummaryError, is_low_detail, summarize

load_dotenv()
st.set_page_config(page_title="Engineering Change Assistant", layout="wide")


@st.cache_resource
def load():
    crs = load_change_requests()
    return crs, Bom.load(), KeywordSearch(crs), EmbeddingSearch(crs)


crs, bom, keyword_search, embedding_search = load()
by_id = crs.set_index("cr_id")
part_labels = {f"{pid} · {name}": pid for pid, name in bom.parts["name"].sort_index().items()}

st.title("Engineering Change Assistant")
st.caption("Finds similar past change requests, traces the BOM impact and summarises risks. "
           "All data is synthetic.")

with st.form("request"):
    title = st.text_input("Title")
    description = st.text_area("Description")
    part_label = st.selectbox("Changed part (optional)", list(part_labels), index=None,
                              placeholder="Type a part name or ID, e.g. pump casing")
    method = st.radio("Search method", ["Embedding", "Keyword (BM25)"], horizontal=True)
    submitted = st.form_submit_button("Find similar changes")

if submitted:
    if not (title + description).strip():
        st.warning("Enter a title or a description.")
        st.stop()
    st.session_state.query = dict(title=title.strip(), description=description.strip(),
                                  part_id=part_labels.get(part_label, ""), method=method)
    st.session_state.pop("summary", None)

query = st.session_state.get("query")
if not query:
    st.stop()

# --- Search ---
engine = embedding_search if query["method"] == "Embedding" else keyword_search
results = engine.search(f"{query['title']}. {query['description']}".strip(" ."), k=5)
matches = [dict(by_id.loc[cr_id], cr_id=cr_id, score=score) for cr_id, score in results]

# --- Impact ---
impact = bom.where_used(query["part_id"]) if query["part_id"] else None
impact_note = "No part given, so the impact is unknown."

left, right = st.columns(2)

with left:
    st.subheader(f"Similar past changes ({query['method']})")
    if not matches:
        st.info("No matches found.")
    for m in matches:
        with st.container(border=True):
            st.markdown(f"**{m['cr_id']}** · {m['title']}")
            badges = [f"score {m['score']:.2f}", m["status"]]
            if is_low_detail(m["description"]):
                badges.append("low detail")
            st.caption(" · ".join(badges))
            st.write(m["description"] or "(no description)")
            if m["outcome_notes"]:
                st.write(f"*Outcome:* {m['outcome_notes']}")

with right:
    st.subheader("Affected assemblies and products")
    if impact is None:
        st.info(impact_note)
    else:
        st.markdown(f"Changed part: **{query['part_id']}** · {bom.name(query['part_id'])}")
        for warning in impact.warnings:
            st.warning(warning)
        st.markdown(f"**Products ({len(impact.products)})**")
        for p in impact.products:
            st.markdown(f"- {p.part_id} · {p.name}  \n  `{' → '.join(p.path)}`")
        assemblies = [a for a in impact.affected if a.type != "product"]
        st.markdown(f"**Assemblies ({len(assemblies)})**")
        st.dataframe([dict(level=a.level, part_id=a.part_id, name=a.name, lifecycle=a.lifecycle_state)
                      for a in assemblies], hide_index=True)

# --- Summary ---
st.subheader("Summary")
request = dict(title=query["title"], description=query["description"], part_id=query["part_id"],
               part_name=bom.name(query["part_id"]) if impact else "")
if not os.environ.get("ANTHROPIC_API_KEY"):
    st.info("Add ANTHROPIC_API_KEY to the .env file to enable the summary.")
elif not matches:
    st.info("No matches to summarise.")
elif st.button("Generate summary (a few cents per summary)"):
    try:
        with st.spinner("Summarising..."):
            st.session_state.summary = summarize(request, matches, impact)
    except SummaryError as error:
        st.error(str(error))
    except anthropic.AuthenticationError:
        st.error("The API key was rejected. Check the .env file.")
    except anthropic.RateLimitError:
        st.error("Rate limit reached. Try again in a minute.")
    except anthropic.APIConnectionError:
        st.error("Could not reach the API. Check the network connection.")
    except anthropic.APIStatusError as error:
        st.error(f"API error {error.status_code}: {error.message}")

summary = st.session_state.get("summary")
if summary:
    for heading, items in (("What similar changes tell us", summary.statements), ("Risks", summary.risks)):
        st.markdown(f"**{heading}**")
        for item in items:
            sources = " ".join(f"`{c}`" for c in item.cited_ids)
            if item.problem:
                st.warning(f"Unsupported ({item.problem}): {item.text} {sources}")
            else:
                st.markdown(f"- {item.text} {sources}")
    st.caption(f"{summary.model} · {summary.input_tokens} input / {summary.output_tokens} output tokens · "
               f"about ${summary.cost_usd:.3f}")
