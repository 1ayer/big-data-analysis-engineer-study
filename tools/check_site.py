"""정적 교재의 HTML 구조와 내부 링크를 검사한다."""

from collections import Counter
from html.parser import HTMLParser
from pathlib import Path
import re
from urllib.parse import unquote, urlsplit


ROOT = Path(__file__).resolve().parents[1]
VOID_TAGS = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
EDITORIAL_META_PHRASES = (
    "처음 한 번만 풀어",
    "처음 보는 약어는",
    "영문은 각각",
    "이 교재는",
    "이 페이지는",
    "자체 제작",
    "자료를 토대로 새로 작성",
    "학습 편의를 위해 계산·재구성",
    "공식 범위 기반 재구성",
    "새로운 사례로 재구성",
    "새로 만든 자료",
    "문항 제작 원칙",
    "실제 기출문제를 제공하지",
    "공식 패키지가 아",
    "한 문장씩 말",
    "답하지 못해도 괜찮",
    "유료 교재·강의·비공개 자료",
)
KNOWN_EDITORIAL_REGRESSIONS = (
    "악성 종양을 양성 클래스",
    "인구분모",
    "수신자 조작 특성-곡선하면적",
    "ROC(receiver operating characteristic)",
    "receiver operating characteristic(ROC)",
    "확률은 관측된 사건의 비율",
)


class PageParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = set()
        self.duplicate_ids = set()
        self.hrefs = []
        self.scripts = []
        self.lang = None
        self.has_title = False
        self.in_title = False
        self.has_viewport = False
        self.section = None
        self.stack = []
        self.recall_count = 0
        self.quiz_count = 0
        self.quiz_by_subject = {}
        self.source_links = 0
        self.misconception_slots = 0
        self.misconception_fields = 0
        self.data_attrs = set()
        self.data_attr_counts = Counter()
        self.text_parts = []
        self.quiz_answers = []
        self.quiz_subject = None
        self.in_quiz_answer = False
        self.figure_count = 0
        self.figcaption_count = 0
        self.svg_count = 0
        self.svg_title_count = 0
        self.svg_desc_count = 0
        self.in_svg = False

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        data_attrs = [key for key in values if key.startswith("data-")]
        self.data_attrs.update(data_attrs)
        self.data_attr_counts.update(data_attrs)
        frame = (tag, values)
        if tag == "figure":
            self.figure_count += 1
        if tag == "figcaption":
            self.figcaption_count += 1
        if tag == "svg":
            self.svg_count += 1
            self.in_svg = True
        if self.in_svg and tag == "title":
            self.svg_title_count += 1
        if self.in_svg and tag == "desc":
            self.svg_desc_count += 1
        if tag == "html":
            self.lang = values.get("lang")
        if tag == "title":
            self.in_title = True
        if tag == "meta" and values.get("name") == "viewport":
            self.has_viewport = True
        element_id = values.get("id")
        if element_id:
            if element_id in self.ids:
                self.duplicate_ids.add(element_id)
            self.ids.add(element_id)
        if tag == "a" and values.get("href"):
            href = values["href"]
            self.hrefs.append(href)
            if self.section == "sources" and urlsplit(href).scheme in {"http", "https"}:
                self.source_links += 1
        if tag == "script" and values.get("src"):
            self.scripts.append(values["src"])
        if tag == "section" and element_id:
            self.section = element_id
        if tag == "details" and self.section == "recall":
            self.recall_count += 1
        classes = values.get("class", "").split()
        if "misconception-slot" in classes:
            self.misconception_slots += 1
        if values.get("data-misconception-field"):
            self.misconception_fields += 1
        if tag == "li" and self.section == "quiz" and self.stack:
            parent_tag, parent_attrs = self.stack[-1]
            if parent_tag == "ol" and "quiz-list" in parent_attrs.get("class", "").split():
                self.quiz_count += 1
                subject = values.get("data-subject")
                values["_quiz_item"] = True
                self.quiz_subject = subject
                if subject:
                    self.quiz_by_subject[subject] = self.quiz_by_subject.get(subject, 0) + 1
        if tag == "strong" and self.section == "quiz":
            self.in_quiz_answer = True
        if tag not in VOID_TAGS:
            self.stack.append(frame)

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False
        while self.stack:
            opened_tag, attrs = self.stack.pop()
            if opened_tag == "strong":
                self.in_quiz_answer = False
            if attrs.get("_quiz_item"):
                self.quiz_subject = None
            if opened_tag == "section" and attrs.get("id") == self.section:
                self.section = None
            if opened_tag == "svg":
                self.in_svg = False
            if opened_tag == tag:
                break

    def handle_data(self, data):
        if data.strip():
            self.text_parts.append(data.strip())
        if self.in_title and data.strip():
            self.has_title = True
        if self.in_quiz_answer and data.strip()[:2] in {"A.", "B.", "C.", "D."}:
            self.quiz_answers.append((self.quiz_subject, data.strip()[0]))


def parse_page(path):
    parser = PageParser()
    parser.feed(path.read_text(encoding="utf-8"))
    return parser


def check():
    pages = sorted(ROOT.rglob("*.html"))
    parsed = {path: parse_page(path) for path in pages}
    errors = []

    if len(pages) != 21:
        errors.append(f"HTML {len(pages)}개(학습 사이트는 정확히 21개 필요)")

    for path, page in parsed.items():
        label = path.relative_to(ROOT)
        source_text = path.read_text(encoding="utf-8")
        if page.lang != "ko":
            errors.append(f"{label}: html lang은 ko여야 합니다")
        if not page.has_title:
            errors.append(f"{label}: 비어 있지 않은 title이 필요합니다")
        if not page.has_viewport:
            errors.append(f"{label}: viewport meta가 필요합니다")
        if page.duplicate_ids:
            errors.append(f"{label}: 중복 id {sorted(page.duplicate_ids)}")
        if not any(urlsplit(src).path.endswith("study.js") for src in page.scripts):
            errors.append(f"{label}: 카드 저장 스크립트 연결이 필요합니다")

        if path.parent.name == "chapters":
            if page.recall_count < 8:
                errors.append(f"{label}: 회상 질문 {page.recall_count}개(최소 8개)")
            if page.quiz_count < 10:
                errors.append(f"{label}: 객관식 {page.quiz_count}개(최소 10개)")
            if page.source_links < 2:
                errors.append(f"{label}: 외부 출처 {page.source_links}개(최소 2개)")
            if page.figure_count < 1:
                errors.append(f"{label}: 개념 관계를 설명하는 figure가 필요합니다")
            if page.figcaption_count != page.figure_count:
                errors.append(f"{label}: 모든 figure에 figcaption이 필요합니다")
            if page.svg_count and (page.svg_title_count < page.svg_count or page.svg_desc_count < page.svg_count):
                errors.append(f"{label}: 모든 SVG에 title과 desc가 필요합니다")
            answer_counts = Counter(answer for _, answer in page.quiz_answers)
            if len(page.quiz_answers) != page.quiz_count:
                errors.append(f"{label}: 문제 수와 정답 해설 수가 같아야 합니다({page.quiz_count}/{len(page.quiz_answers)})")
            missing_answers = set("ABCD") - set(answer_counts)
            if missing_answers:
                errors.append(f"{label}: 단원문제 정답 위치에 {sorted(missing_answers)}가 없습니다({dict(answer_counts)})")
            if len(set(answer_counts.values())) == 1:
                errors.append(f"{label}: 단원문제 정답 위치를 기계적으로 균등 배치하지 않습니다({dict(answer_counts)})")

            if path.name != "00-foundations.html":
                for value in ("2024-01-01~2026-12-31", "2026-08-31"):
                    if value not in source_text:
                        errors.append(f"{label}: 공식 출제기준 정보 '{value}'가 필요합니다")
                for phrase in (
                    "먼저 답해 보고 펼쳐 보세요",
                    ">개념 연결<",
                    ">함께 볼 개념<",
                    ">이 단원을 만든 자료<",
                    "설명과 문제는 공식·1차 자료를 대조해 새로 작성했다.",
                ):
                    if phrase in source_text:
                        errors.append(f"{label}: 반복 템플릿 문구 '{phrase.strip('<>')}'를 문맥에 맞게 고칩니다")

        if path.name == "mock-exam.html":
            if page.quiz_count != 80:
                errors.append(f"{label}: 모의고사 {page.quiz_count}개(정확히 80개 필요)")
            for subject in ("1", "2", "3", "4"):
                count = page.quiz_by_subject.get(subject, 0)
                if count != 20:
                    errors.append(f"{label}: {subject}과목 {count}개(정확히 20개 필요)")
            timer_attrs = {
                "data-mock-timer", "data-mock-timer-display", "data-mock-timer-start",
                "data-mock-timer-pause", "data-mock-timer-reset", "data-mock-timer-status",
            }
            if not timer_attrs.issubset(page.data_attrs):
                errors.append(f"{label}: 120분 타이머 연결 속성이 모두 필요합니다")
            for subject in ("1", "2", "3", "4"):
                answer_counts = Counter(answer for item_subject, answer in page.quiz_answers if item_subject == subject)
                if set(answer_counts) != set("ABCD"):
                    errors.append(f"{label}: {subject}과목 정답 위치에 A~D가 모두 필요합니다({dict(answer_counts)})")
                if len(set(answer_counts.values())) == 1:
                    errors.append(f"{label}: {subject}과목 정답 위치를 기계적으로 균등 배치하지 않습니다({dict(answer_counts)})")
            answer_rows = re.findall(r'<p><strong>[1-4]과목:</strong>(.*?)</p>', source_text, re.S)
            answer_key = {int(number): answer for number, answer in re.findall(r"(\d+)\s+([ABCD])", " ".join(answer_rows))}
            quiz_key = dict(enumerate((answer for _, answer in page.quiz_answers), start=1))
            if answer_key != quiz_key:
                errors.append(f"{label}: 전체 정답표가 문항별 정답과 일치해야 합니다")

        text = " ".join(page.text_parts)
        for phrase in EDITORIAL_META_PHRASES:
            if phrase in source_text:
                errors.append(f"{label}: 집필 과정이 드러나는 문구 '{phrase}'를 독자용 설명으로 바꿉니다")
        for phrase in KNOWN_EDITORIAL_REGRESSIONS:
            if phrase in source_text:
                errors.append(f"{label}: 이미 교정한 문제 문구 '{phrase}'가 다시 들어갔습니다")
        if path.name == "index.html":
            if "data-study-dashboard" not in page.data_attrs:
                errors.append(f"{label}: 학습 현황 대시보드가 필요합니다")
            if "data-chapter-progress" not in page.data_attrs or page.data_attr_counts["data-chapter-unit"] != 12:
                errors.append(f"{label}: 공식 12단원 진도판과 단원 연결이 필요합니다")
            for value in ("2024-01-01~2026-12-31", "2026-08-31", "chapters/00-foundations.html"):
                if value not in source_text:
                    errors.append(f"{label}: 공식 기준 또는 기초 안내 '{value}'가 필요합니다")

        if path.name == "exam-guide.html":
            if page.source_links < 5:
                errors.append(f"{label}: 공식 시험 자료 링크 {page.source_links}개(최소 5개)")
            for value in ("8월 3일~7일", "8월 21일", "9월 23일~10월 7일", "11월 13일", "12월 11일~15일"):
                if value not in text:
                    errors.append(f"{label}: 2026년 제13회 공식 일정 '{value}'가 필요합니다")
            for value in ("09:30", "10:00~12:00", "11:00부터", "10:00~13:00", "11:30부터", "10:30부터"):
                if value not in text:
                    errors.append(f"{label}: 시험시간 정보 {value}가 필요합니다")

        if path.name == "practical-pipeline.html":
            practical_facts = {
                "Chrome·CBT 환경": ("Chrome", "CBT"),
                "1분 실행 제한": ("1분",),
                "추가 패키지 설치 제한": ("추가 패키지", "설치"),
                "출제 경향 비보장": ("출제 경향", "보장"),
            }
            for fact, tokens in practical_facts.items():
                if not all(token in text for token in tokens):
                    errors.append(f"{label}: 공식 실기 환경 안내 '{fact}'가 필요합니다")

        expected_quizzes = {"modeling-challenge.html": 20, "formula-drills.html": 15}
        if path.name in expected_quizzes and page.quiz_count != expected_quizzes[path.name]:
            errors.append(f"{label}: 문제 {page.quiz_count}개(정확히 {expected_quizzes[path.name]}개 필요)")
        if path.name == "modeling-challenge.html":
            answer_counts = Counter(answer for _, answer in page.quiz_answers)
            if set(answer_counts) != set("ABCD"):
                errors.append(f"{label}: 정답 위치에 A~D가 모두 필요합니다({dict(answer_counts)})")
            if len(set(answer_counts.values())) == 1:
                errors.append(f"{label}: 정답 위치를 기계적으로 균등 배치하지 않습니다({dict(answer_counts)})")
        if path.name == "formula-drills.html":
            answer_counts = Counter(answer for _, answer in page.quiz_answers)
            if set(answer_counts) != set("ABCD"):
                errors.append(f"{label}: 정답 위치에 A~D가 모두 필요합니다({dict(answer_counts)})")
            if len(set(answer_counts.values())) == 1:
                errors.append(f"{label}: 정답 위치를 기계적으로 균등 배치하지 않습니다({dict(answer_counts)})")

        if path.name == "misconception-lab.html":
            if page.misconception_slots != 7:
                errors.append(f"{label}: 오개념 기록 {page.misconception_slots}개(정확히 7개 필요)")
            if page.misconception_fields != 35:
                errors.append(f"{label}: 오개념 입력칸 {page.misconception_fields}개(정확히 35개 필요)")

        for href in page.hrefs:
            parts = urlsplit(href)
            if parts.scheme or parts.netloc or href.startswith(("mailto:", "tel:")):
                continue
            target = path if not parts.path else (path.parent / unquote(parts.path)).resolve()
            if not target.exists():
                errors.append(f"{label}: 없는 링크 대상 {href}")
                continue
            if parts.fragment and target.suffix.lower() == ".html":
                target_page = parsed.get(target) or parse_page(target)
                if unquote(parts.fragment) not in target_page.ids:
                    errors.append(f"{label}: 없는 앵커 {href}")

        for src in page.scripts:
            parts = urlsplit(src)
            if parts.scheme or parts.netloc:
                continue
            target = (path.parent / unquote(parts.path)).resolve()
            if not target.exists():
                errors.append(f"{label}: 없는 스크립트 {src}")

    total_quizzes = sum(page.quiz_count for page in parsed.values())
    if total_quizzes != 297:
        errors.append(f"전체 문제 {total_quizzes}개(기존 287개와 기초 10개, 정확히 297개 필요)")

    css = (ROOT / "styles.css").read_text(encoding="utf-8")
    if css.count("{") != css.count("}"):
        errors.append("styles.css: 중괄호 수가 맞지 않습니다")
    for token, label in (
        ("@media (max-width: 680px)", "모바일 레이아웃"),
        (".table-wrap", "표 스크롤 영역"),
        ("overflow-x: auto", "가로 넘침 처리"),
        ("@media print", "인쇄 레이아웃"),
        ("details > *:not(summary)", "인쇄 답안 펼침"),
        (".card-save-button", "카드 후보 버튼"),
        (".card-dialog", "저장 카드 목록"),
        (".misconception-slot", "오개념 교정 기록"),
        (".study-dashboard", "학습 현황 대시보드"),
        (".study-record", "학습일 기록"),
        (".chapter-progress", "12단원 진도판"),
        (".learning-figure", "개념 그림"),
        (".learning-figure > svg", "그림 내부 가로 스크롤"),
        (".visual-flow:not(figure)", "도식 컨테이너와 figure 구분"),
        ("[data-mock-timer-display]", "모의고사 타이머"),
    ):
        if token not in css:
            errors.append(f"styles.css: {label} 규칙이 필요합니다")

    practical = ROOT / "examples" / "practical_pipeline.py"
    if not practical.exists():
        errors.append("examples/practical_pipeline.py: 실행 예제가 필요합니다")
    else:
        code = practical.read_text(encoding="utf-8")
        for token in ("Pipeline", "ColumnTransformer", "train_test_split", "cross_val_score", "to_csv"):
            if token not in code:
                errors.append(f"examples/practical_pipeline.py: {token} 단계가 필요합니다")

    study_script = (ROOT / "study.js").read_text(encoding="utf-8")
    for token, label in (
        ("bigdata-study-data-v1", "통합 학습 기록 저장"),
        ("localDateString", "현지 날짜 처리"),
        ("makeStudyBackup", "통합 JSON 백업"),
        ("setupMockTimer", "120분 타이머 동작"),
        ("chapterProgressSummary", "과목별 진도 집계"),
    ):
        if token not in study_script:
            errors.append(f"study.js: {label} 구현이 필요합니다")

    if errors:
        raise SystemExit("\n".join(errors))
    print(f"교재 검사 통과: HTML {len(pages)}개, 내부 링크·단원 계약·카드 도구·CSS 확인")


if __name__ == "__main__":
    check()
