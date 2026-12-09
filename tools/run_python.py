TOOL = {
    "type": "function",
    "function": {
        "name": "run_python",
        "description": (
            "Run Python code on the user's computer and get its printed output. Use it for any arithmetic beyond "
            "the trivial, statistics, unit conversions, dates, and for analysing data files the user attached "
            "(they are in the current folder under their file names, e.g. pd.read_csv('sales.csv') or "
            "pd.read_excel('budget.xlsx')). pandas, numpy and matplotlib are available. print() the results. "
            "To make a chart, draw it with matplotlib and call plt.show(); it is shown to the user. "
            "The user sees the code and must approve it before it runs."),
        "parameters": {
            "type": "object",
            "properties": {"code": {"type": "string", "description": "Complete Python code to run"}},
            "required": ["code"],
        },
    },
}


def run(code):  # never called directly: the app asks the user first, then runs it with coderun.py
    raise RuntimeError("run_python must go through the approval step")
