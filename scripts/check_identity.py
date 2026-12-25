"""Local, synthetic HTTP smoke test. Never print request bodies, headers or responses."""

from pathlib import Path
from uuid import UUID

import httpx


def expect(response: httpx.Response, status: int) -> None:
    if response.status_code != status:
        raise SystemExit(f"Expected {status}, received {response.status_code}")
    print(f"{response.request.method} {status}")


def main() -> None:
    path = Path(__file__).resolve().parents[1] / ".env.customers"
    credentials = dict(line.split("=", 1) for line in path.read_text(encoding="ascii").splitlines())
    with httpx.Client(
        base_url="http://127.0.0.1:8000/api/v1/", trust_env=False, follow_redirects=False
    ) as client:
        login = client.post(
            "auth/login", json={"username": "alice", "password": credentials["DEMO_ALICE"]}
        )
        expect(login, 200)
        headers = {"Authorization": "Bearer " + login.json()["access_token"]}
        own = "accounts/" + str(UUID(login.json()["account_id"]))
        try:
            expect(client.get(own, headers=headers), 200)
            expect(client.get(own + "/transactions", headers=headers), 200)
            denial = client.get("accounts/" + str(UUID(int=12)), headers=headers)
            expect(denial, 404)
            if denial.json() != {
                "error": {
                    "code": "RESOURCE_NOT_FOUND",
                    "message": "Resource not found.",
                    "request_id": denial.headers["x-request-id"],
                }
            }:
                raise SystemExit("Unexpected denial projection")
        finally:
            expect(client.post("auth/logout", headers=headers), 204)
        expect(client.get(own, headers=headers), 401)


if __name__ == "__main__":
    main()
