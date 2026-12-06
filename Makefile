.PHONY: run test

run:
	docker build -t yubi-bond-engine . && docker run --rm yubi-bond-engine

test:
	docker build -t yubi-bond-engine . && docker run --rm yubi-bond-engine python -m unittest discover -s tests -v

