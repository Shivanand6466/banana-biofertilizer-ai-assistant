git init
git add .
git status   # verify .env, hardware/config.h, data/*.db, __pycache__/ are NOT listed
git commit -m "Initial commit: Banana Bio-Fertilizer AI Assistant (Python/Streamlit)"
git branch -M main
git remote add origin https://github.com/<YOUR_USERNAME>/<YOUR_REPO>.git
git push -u origin main
