.PHONY: test demo notebook dashboard all
test:
	python -m pytest -q
demo:
	python examples/run_all_tasks.py > /dev/null && echo "outputs/ refreshed"
dashboard: demo
	python examples/build_dashboard.py
notebook: demo
	python examples/build_notebook.py && python -m jupyter nbconvert --to notebook --execute --inplace notebook.ipynb
all: test dashboard notebook
