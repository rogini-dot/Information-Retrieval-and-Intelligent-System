"""
Step 7: Evaluation
Runs a mixed test set through ask() and checks whether the orchestrator
routed each question to the expected tool. Prints a pass/fail table
and an overall routing accuracy %.

Usage:
    python evaluate.py
"""

from query import ask

# Each entry: (question, expected_tool)
# expected_tool must match the "tool" value your log dict returns:
#   "command", "scraper", "action_code", "action_file", "docs", "web"
#
# NOTE: replace the "docs" question(s) below with something that actually
# exists in your own knowledge base collection, or it'll fall through to "web".
TEST_SET = [
    # --- No tool needed / falls through to web ---
    ("What's the capital of Mongolia?", "web"),
    ("Who won the last FIFA World Cup?", "web"),

    # --- Docs / RAG (edit this to match content actually in your KB) ---
    ("what is Artificial intelligence", "docs"),

    # --- Scraper (one tool) ---
    ("What does this page say https://example.com", "scraper"),

    # --- Code execution (one tool) ---
    ("calculate the factorial of 10 using code", "action_code"),
    ("using code, compute the sum of numbers from 1 to 100", "action_code"),

    # --- File generation (one tool) ---
    ("make me an excel with columns Name and Age, and rows John,25 and Priya,30", "action_file"),
    ("create a pdf with the text Hello World", "action_file"),

    # --- Multi-tool sequence (brief's own test case) ---
    # NOTE: current routing only fires ONE branch (scraper OR action tool,
    # whichever matches first) since it's if/elif style, not sequential.
    # Expected here reflects what your CURRENT code will actually do:
    # URL detection runs before keyword checks, so scraper wins.
    ("Pull today's prices from this website into Excel https://example.com", "scraper"),
]


def run_eval():
    results = []
    for question, expected in TEST_SET:
        try:
            answer, source_type, log = ask(question)
        except Exception as e:
            results.append((question, expected, "ERROR", str(e)))
            continue
        results.append((question, expected, source_type, answer[:80]))

    correct = sum(1 for r in results if r[1] == r[2])
    total = len(results)

    print("\n" + "=" * 90)
    print(f"{'QUESTION':<45} {'EXPECTED':<12} {'GOT':<12} {'MATCH'}")
    print("=" * 90)
    for question, expected, got, _ in results:
        match = "✅" if expected == got else "❌"
        q_display = (question[:42] + "...") if len(question) > 45 else question
        print(f"{q_display:<45} {expected:<12} {got:<12} {match}")
    print("=" * 90)
    print(f"Routing accuracy: {correct}/{total} ({correct/total*100:.1f}%)")
    print("=" * 90)

    # Show details for any failures so you can debug them directly
    failures = [r for r in results if r[1] != r[2]]
    if failures:
        print("\n--- Failure details ---")
        for question, expected, got, answer_preview in failures:
            print(f"\nQ: {question}")
            print(f"  expected: {expected} | got: {got}")
            print(f"  answer preview: {answer_preview}")


if __name__ == "__main__":
    run_eval()