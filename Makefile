.PHONY: check test compile run

check:
	PYTHONPATH=. python3 -m funny_compiler check examples/arithmetic.funny

test:
	PYTHONPATH=. python3 -m unittest discover -s tests -v

compile:
	PYTHONPATH=. python3 -m funny_compiler compile examples/arithmetic.funny --out build

run:
	PYTHONPATH=. python3 -m funny_compiler run examples/arithmetic.funny --out build --function factorial --args 6
