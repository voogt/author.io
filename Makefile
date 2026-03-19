.PHONY: install-frontend frontend backend dev

install-frontend:
	cd frontend && npm install

frontend:
	cd frontend && npm run dev

backend:
	cd backend && python3 -m pip install -r requirements.txt && python3 app.py

dev:
	@set -e; \
	(cd backend && python3 -m pip install -r requirements.txt && python3 app.py) & BACKEND_PID=$$!; \
	(cd frontend && npm run dev) & FRONTEND_PID=$$!; \
	trap 'kill $$BACKEND_PID $$FRONTEND_PID 2>/dev/null || true' INT TERM EXIT; \
	wait
