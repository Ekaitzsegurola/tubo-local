.PHONY: run test check install uninstall purge clean

PYTHON := /usr/bin/python3

run:
	./scripts/run-dev.sh

test:
	PYTHONPATH=src $(PYTHON) -m unittest discover -s tests -v

check:
	PYTHONPATH=src $(PYTHON) -m compileall -q src tests
	PYTHONPATH=src $(PYTHON) -m unittest discover -s tests -v
	sed -e 's|@EXEC@|/tmp/tubo-local|g' packaging/com.sockand.TuboLocal.desktop.in > /tmp/com.sockand.TuboLocal.desktop
	desktop-file-validate /tmp/com.sockand.TuboLocal.desktop
	rm -f /tmp/com.sockand.TuboLocal.desktop
	@if command -v shellcheck >/dev/null 2>&1; then shellcheck scripts/*.sh packaging/tubo-local.in; fi

install:
	./scripts/install.sh

uninstall:
	./scripts/uninstall.sh

purge:
	./scripts/uninstall.sh --purge

clean:
	find src tests -type d -name __pycache__ -prune -exec rm -rf {} +
	rm -rf build dist .coverage htmlcov
