"""Start RecruitO with optional Gemini settings from a separate local dotenv file."""
import argparse
import os

from dotenv import dotenv_values
import uvicorn


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--gemini-env", help="Read only the Gemini key and model from this file")
    args = parser.parse_args()
    if args.gemini_env:
        values = dotenv_values(args.gemini_env, interpolate=False)
        for name in ("GEMINI_API_KEY", "GEMINI_MODEL"):
            if not values.get(name):
                parser.error(f"Missing {name} in the specified file")
            os.environ[name] = values[name]
        del values
    uvicorn.run("app.main:app", host="127.0.0.1", port=8000, access_log=False)
