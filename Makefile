.PHONY: mcpb test

mcpb:
	./scripts/build_mcpb.sh

test:
	uv run pytest
