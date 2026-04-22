import streamlit as st
import json
import re
import os
from datetime import datetime
from groq import Groq

# ── Page config ───────────────────────────────────────────────
st.set_page_config(
    page_title="Page Index SEO Analyzer",
    page_icon="🔍",
    layout="wide"
)

# ── Session state init ────────────────────────────────────────
if "page_data" not in st.session_state:
    st.session_state.page_data = None
if "optimized_text" not in st.session_state:
    st.session_state.optimized_text = None
if "ai_error" not in st.session_state:
    st.session_state.ai_error = None
if "saved_filename" not in st.session_state:
    st.session_state.saved_filename = None

# ── Default SEO rules ─────────────────────────────────────────
DEFAULT_RULES = {
    "page_index_technique": {
        "index_if_all": {
            "conditions": [
                "word_count >= 600",
                "internal_links >= 2",
                "h1_present == true",
                "primary_keyword_in_first_100_words == true"
            ]
        }
    }
}


# ─────────────────────────────────────────────────────────────
# NODE 1 — Structure
# ─────────────────────────────────────────────────────────────
def run_structure(blog_text: str, seo_rules: dict) -> dict:
    lines = blog_text.split("\n")
    headings = []
    word_count = 0
    paragraph_count = 0
    internal_links = 0
    external_links = 0
    has_h1 = False
    primary_keyword = ""

    h1_match = re.search(r"^#\s+(.*)", blog_text, re.MULTILINE)
    if h1_match:
        primary_keyword = re.split(r"[:\-]", h1_match.group(1))[0].strip().lower()
        has_h1 = True

    for line in lines:
        trimmed = line.strip()
        if not trimmed:
            continue
        h = re.match(r"^(#{1,3})\s+(.*)", trimmed)
        if h:
            headings.append({"level": len(h.group(1)), "text": h.group(2).strip()})
        ext = re.findall(r"\[([^\]]+)\]\((https?://[^)]+)\)", trimmed)
        external_links += len(ext)
        internal = re.findall(r"\[([^\]]+)\]\((/[^)]+)\)", trimmed)
        internal_links += len(internal)
        word_count += len(trimmed.split())
        if not trimmed.startswith("#") and len(trimmed) > 40:
            paragraph_count += 1

    first_600 = blog_text[:600].lower()
    keyword_in_intro = primary_keyword in first_600 if primary_keyword else False

    idx_rules = seo_rules.get("page_index_technique", {}).get("index_if_all", {}).get("conditions", [])
    min_words = 600
    min_internal = 2
    for c in idx_rules:
        m = re.search(r"word_count\s*>=\s*(\d+)", c)
        if m:
            min_words = int(m.group(1))
        m2 = re.search(r"internal_links\s*>=\s*(\d+)", c)
        if m2:
            min_internal = int(m2.group(1))

    indexable = (
        word_count >= min_words
        and internal_links >= min_internal
        and has_h1
        and keyword_in_intro
    )

    return {
        "structure": {
            "headings": headings,
            "wordCount": word_count,
            "paragraphCount": paragraph_count,
            "internalLinks": internal_links,
            "externalLinks": external_links,
            "primaryKeyword": primary_keyword,
        },
        "validation": {
            "indexable": indexable,
            "wordCount_met": word_count >= min_words,
            "internal_links_met": internal_links >= min_internal,
            "h1_present": has_h1,
            "keyword_in_intro": keyword_in_intro,
            "min_words": min_words,
            "min_internal": min_internal,
        },
        "raw_markdown": blog_text,
        "seo_rules": seo_rules,
    }


# ─────────────────────────────────────────────────────────────
# NODE 2 — Page Index
# ─────────────────────────────────────────────────────────────
def run_page_index(data: dict) -> dict:
    struct = data["structure"]
    validation = data["validation"]

    tree = {"h1": None, "h2_branches": [], "crawl_depth": 0}
    for h in struct["headings"]:
        slug = re.sub(r"\W+", "-", h["text"].lower()).strip("-")[:60]
        if h["level"] == 1:
            tree["h1"] = {"text": h["text"], "slug": slug, "children": []}
        elif h["level"] == 2:
            tree["h2_branches"].append({"text": h["text"], "slug": slug, "index": "eligible", "children": []})
        elif h["level"] == 3 and tree["h2_branches"]:
            tree["h2_branches"][-1]["children"].append({"text": h["text"], "slug": slug})

    tree["crawl_depth"] = max((h["level"] for h in struct["headings"]), default=1)

    actions = []
    if struct["wordCount"] < validation["min_words"]:
        actions.append(f"Expand content to {validation['min_words']}+ words (current: {struct['wordCount']})")
    if struct["internalLinks"] < validation["min_internal"]:
        actions.append("Add 2+ internal links to related content")
    if not validation["keyword_in_intro"]:
        actions.append("Include primary keyword in first 100 words")

    keyword = struct["primaryKeyword"] or "target keyword"
    base_slug = tree["h1"]["slug"] if tree["h1"] else re.sub(r"\W+", "-", keyword)[:50]
    title_tag = f"{keyword.capitalize()}: Complete Guide"
    meta_desc = f"Learn about {keyword}. Expert insights, practical tips, and data-driven strategies."

    schema = {
        "@context": "https://schema.org",
        "@type": "Article",
        "headline": title_tag,
        "description": meta_desc,
        "author": {"@type": "Organization", "name": "Editorial Team"},
        "publisher": {"@type": "Organization", "name": "Site Publisher"},
        "mainEntityOfPage": {"@type": "WebPage", "@id": f"/blog/{base_slug}"},
    }

    publish_ready = validation["indexable"] and len(actions) == 0

    return {
        "page_index_tree": tree,
        "optimization_actions": actions,
        "seo_payload": {
            "title_tag": title_tag,
            "meta_description": meta_desc,
            "url_slug": base_slug,
            "canonical_url": f"/blog/{base_slug}",
            "robots_meta": "index, follow" if publish_ready else "noindex, follow",
            "schema_json": json.dumps(schema, indent=2),
        },
        "publish_ready": publish_ready,
        "review_needed": not publish_ready,
        "raw_markdown": data["raw_markdown"],
        "validation": validation,
        "structure": struct,
    }


# ─────────────────────────────────────────────────────────────
# NODE 3 — AI Agent
# ─────────────────────────────────────────────────────────────
def run_ai_agent(page_data: dict, groq_api_key: str) -> str:
    client = Groq(api_key=groq_api_key)

    system_prompt = """You are a Senior SEO Content Editor. Apply ONLY the requested fixes to the blog post. Preserve all original headings, facts, examples, and markdown formatting.

ACTION RULES:

1. "Include primary keyword in first 100 words"
   - Add it naturally in the first 1-2 sentences. Do not force it.

2. "Add 2+ internal links"
   - Insert 2-3 links: [descriptive anchor text](/blog/related-slug)
   - Place contextually. Never use "click here" or "read more".

3. "Expand content to X+ words"
   - Add real examples, data points, step-by-step breakdowns.
   - No filler. Keep 2-4 line paragraph rhythm.

STRICT RULES:
- Keep all existing headings, bold, lists, tables intact
- Never use: "delve", "tapestry", "game-changer", "unlock the potential"
- Never rewrite sections that are already fine

OUTPUT FORMAT — return ONLY valid JSON, no markdown fences, no extra text:
{"optimized_markdown": "<full blog post with fixes applied>"}"""

    actions_text = "\n".join([f"- {a}" for a in page_data["optimization_actions"]])
    user_prompt = f"""Apply these fixes:

{actions_text}

BLOG TITLE: {page_data['seo_payload']['title_tag']}
META: {page_data['seo_payload']['meta_description']}

BLOG POST:
{page_data['raw_markdown']}"""

    response = client.chat.completions.create(
        model="meta-llama/llama-4-scout-17b-16e-instruct",
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        max_tokens=8000,
        temperature=0.3,
    )

    raw = response.choices[0].message.content

    # Clean markdown fences if model wrapped output
    clean = re.sub(r"```json\s*", "", raw)
    clean = re.sub(r"```\s*", "", clean).strip()

    # Try to parse JSON
    try:
        parsed = json.loads(clean)
        return parsed.get("optimized_markdown", clean)
    except json.JSONDecodeError:
        # Fallback: extract JSON object from surrounding text
        match = re.search(r'\{"optimized_markdown"\s*:\s*"(.*?)"\s*\}', clean, re.DOTALL)
        if match:
            return match.group(1).replace("\\n", "\n").replace('\\"', '"')
        # Last resort: return raw text
        return raw


# ─────────────────────────────────────────────────────────────
# File save helper
# ─────────────────────────────────────────────────────────────
def save_to_file(content: str, filename: str) -> str:
    os.makedirs("outputs", exist_ok=True)
    filepath = os.path.join("outputs", filename)
    with open(filepath, "w", encoding="utf-8") as f:
        f.write(content)
    return filepath


# ─────────────────────────────────────────────────────────────
# UI
# ─────────────────────────────────────────────────────────────
st.title("🔍 Page Index SEO Analyzer")
st.markdown("Validates your blog against SEO rules and auto-fixes it with AI if it fails.")

# ── Sidebar ───────────────────────────────────────────────────
with st.sidebar:
    st.header("⚙️ Configuration")
    groq_api_key = st.text_input(
        "Groq API Key",
        type="password",
        placeholder="gsk_...",
        help="Get your free key at console.groq.com"
    )

    st.divider()
    st.subheader("SEO Rules (rules.json)")

    rules_file = st.file_uploader("Upload rules.json", type=["json"])
    if rules_file:
        try:
            seo_rules = json.load(rules_file)
            st.success("✅ rules.json loaded")
        except Exception:
            st.error("❌ Could not parse — using defaults")
            seo_rules = DEFAULT_RULES
    else:
        rules_input = st.text_area(
            "Or edit rules directly",
            value=json.dumps(DEFAULT_RULES, indent=2),
            height=260,
        )
        try:
            seo_rules = json.loads(rules_input)
            st.success("✅ Valid JSON")
        except Exception:
            st.error("❌ Invalid JSON — using defaults")
            seo_rules = DEFAULT_RULES

    # Show saved output files
    if os.path.exists("outputs") and os.listdir("outputs"):
        st.divider()
        st.subheader("📁 Saved outputs")
        for f in sorted(os.listdir("outputs"), reverse=True)[:5]:
            st.caption(f"• {f}")

# ── Blog input ────────────────────────────────────────────────
blog_input = st.text_area(
    "📝 Paste your blog post (Markdown)",
    height=300,
    placeholder="# Your Blog Title\n\nStart your blog post here...",
)

run_btn = st.button("🚀 Run Page Index Analysis", type="primary", use_container_width=True)

# ── Run analysis ──────────────────────────────────────────────
if run_btn:
    if not blog_input.strip():
        st.warning("Please paste a blog post first.")
        st.stop()

    # Clear previous AI result on new analysis
    st.session_state.optimized_text = None
    st.session_state.ai_error = None
    st.session_state.saved_filename = None

    with st.spinner("Running Structure node..."):
        struct_data = run_structure(blog_input, seo_rules)

    with st.spinner("Running Page Index node..."):
        page_data = run_page_index(struct_data)

    st.session_state.page_data = page_data

# ── Show results ──────────────────────────────────────────────
if st.session_state.page_data:
    page_data = st.session_state.page_data

    tab1, tab2, tab3, tab4 = st.tabs([
        "📊 Validation",
        "🌲 Page Index Tree",
        "🏷️ SEO Payload",
        "✨ AI Agent Fix",
    ])

    # ── Tab 1 — Validation ────────────────────────────────────
    with tab1:
        v = page_data["validation"]
        s = page_data["structure"]

        col1, col2, col3, col4 = st.columns(4)
        col1.metric("Word Count", s["wordCount"], delta=f"min {v['min_words']}")
        col2.metric("Internal Links", s["internalLinks"], delta=f"min {v['min_internal']}")
        col3.metric("Paragraphs", s["paragraphCount"])
        col4.metric("External Links", s["externalLinks"])

        st.divider()

        for label, passed in {
            "H1 heading present": v["h1_present"],
            f"Word count ≥ {v['min_words']}": v["wordCount_met"],
            f"Internal links ≥ {v['min_internal']}": v["internal_links_met"],
            "Primary keyword in first 100 words": v["keyword_in_intro"],
        }.items():
            st.markdown(f"{'✅' if passed else '❌'} **{label}**")

        st.divider()

        if page_data["publish_ready"]:
            st.success("🎉 PUBLISH READY — All checks passed. Robots: `index, follow`")
        else:
            st.error("⚠️ REVIEW NEEDED — Blog does not meet indexing requirements.")
            st.markdown("**Actions required:**")
            for a in page_data["optimization_actions"]:
                st.markdown(f"- {a}")

        st.markdown(f"**Primary keyword:** `{s['primaryKeyword'] or 'Not detected'}`")

    # ── Tab 2 — Page Index Tree ───────────────────────────────
    with tab2:
        tree = page_data["page_index_tree"]
        st.subheader("Heading hierarchy")

        if tree["h1"]:
            st.markdown(f"**H1:** {tree['h1']['text']}")
            st.code(f"/blog/{tree['h1']['slug']}", language="text")
        else:
            st.warning("No H1 found.")

        for i, h2 in enumerate(tree["h2_branches"], 1):
            with st.expander(f"H2 {i}: {h2['text']}"):
                st.code(f"/{h2['slug']}", language="text")
                st.caption(f"Index: `{h2['index']}`")
                for h3 in h2.get("children", []):
                    st.markdown(f"&nbsp;&nbsp;&nbsp;&nbsp;↳ **H3:** {h3['text']} — `/{h3['slug']}`")
                if not h2.get("children"):
                    st.caption("No H3 sub-headings")

        st.metric("Crawl Depth", tree["crawl_depth"])

    # ── Tab 3 — SEO Payload ───────────────────────────────────
    with tab3:
        sp = page_data["seo_payload"]
        c1, c2 = st.columns(2)
        with c1:
            st.markdown("**Title tag**")
            st.code(sp["title_tag"], language="text")
            st.markdown("**Canonical URL**")
            st.code(sp["canonical_url"], language="text")
            st.markdown("**Robots meta**")
            color = "green" if sp["robots_meta"] == "index, follow" else "red"
            st.markdown(f":{color}[`{sp['robots_meta']}`]")
        with c2:
            st.markdown("**Meta description**")
            st.code(sp["meta_description"], language="text")
            st.markdown("**URL slug**")
            st.code(sp["url_slug"], language="text")

        st.divider()
        st.markdown("**Schema.org JSON-LD**")
        st.code(sp["schema_json"], language="json")

    # ── Tab 4 — AI Agent Fix ──────────────────────────────────
    with tab4:
        if page_data["publish_ready"]:
            st.success("✅ No AI fix needed — blog already passes all checks.")
            st.markdown(page_data["raw_markdown"])

        else:
            st.markdown("**Actions the AI agent will apply:**")
            for a in page_data["optimization_actions"]:
                st.markdown(f"- {a}")
            st.divider()

            if not groq_api_key:
                st.warning("⚠️ Add your Groq API key in the sidebar to enable the AI agent.")

            else:
                # Run AI agent button
                if st.button("🤖 Run AI Agent", type="primary", use_container_width=True, key="ai_btn"):
                    st.session_state.optimized_text = None
                    st.session_state.ai_error = None
                    st.session_state.saved_filename = None

                    with st.spinner("🤖 AI agent applying optimizations — this may take 30–60 seconds..."):
                        try:
                            result = run_ai_agent(page_data, groq_api_key)
                            st.session_state.optimized_text = result
                            st.session_state.ai_error = None

                            # Auto-save to file
                            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                            slug = page_data["seo_payload"]["url_slug"][:30]
                            filename = f"optimized_{slug}_{timestamp}.md"
                            save_to_file(result, filename)
                            st.session_state.saved_filename = filename

                        except Exception as e:
                            st.session_state.ai_error = str(e)
                            st.session_state.optimized_text = None

                # Show error if any
                if st.session_state.ai_error:
                    st.error(f"❌ Error: {st.session_state.ai_error}")
                    st.info("Check your Groq API key is valid, or try again if the model timed out.")

                # Show result if available
                if st.session_state.optimized_text:
                    st.success("✅ Optimization complete!")

                    if st.session_state.saved_filename:
                        st.info(f"💾 Saved to: `outputs/{st.session_state.saved_filename}`")

                    # Download button
                    st.download_button(
                        label="⬇️ Download optimized markdown",
                        data=st.session_state.optimized_text,
                        file_name=st.session_state.saved_filename or "optimized_blog.md",
                        mime="text/markdown",
                        use_container_width=True,
                    )

                    st.divider()

                    # Toggle between rendered and raw
                    view_mode = st.radio(
                        "View as:",
                        ["Rendered markdown", "Raw markdown"],
                        horizontal=True,
                    )

                    if view_mode == "Rendered markdown":
                        st.markdown(st.session_state.optimized_text)
                    else:
                        st.text_area(
                            "Raw optimized markdown",
                            value=st.session_state.optimized_text,
                            height=600,
                        )
