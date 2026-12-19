"""Paid data providers. Each needs its own API key in the environment and spends against a cap.

Request shapes follow the vendors' public API docs as read on 2026-12-18:
  Exa        POST https://api.exa.ai/search                        header x-api-key
  Apollo     GET  https://api.apollo.io/api/v1/organizations/enrich   1 credit
             POST https://api.apollo.io/api/v1/mixed_people/api_search 0 credits
             POST https://api.apollo.io/api/v1/people/match           1 credit when an email is found
  BounceBan  GET  https://api-waterfall.bounceban.com/v1/verify/single 1 credit, header Authorization
"""
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request


class Transient(Exception):
    """Worth retrying: rate limit, timeout or server error."""


class OverBudget(Exception):
    """The spending cap for this provider is used up."""


class NoKey(Exception):
    """No API key in the environment for this provider."""


def http_json(method, url, headers, body=None, timeout=90):
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(url, data=data, method=method, headers={
        "Content-Type": "application/json", "Accept": "application/json", "Cache-Control": "no-cache", **headers})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode() or "{}")
    except urllib.error.HTTPError as error:
        if error.code in (408, 429) or error.code >= 500:
            raise Transient(f"HTTP {error.code}") from None
        raise RuntimeError(f"HTTP {error.code} from {urllib.parse.urlsplit(url).netloc}") from None
    except (urllib.error.URLError, TimeoutError, ConnectionError) as error:
        raise Transient(str(error)) from None


def retry(call, attempts=4, wait=2.0, sleep=time.sleep):
    for attempt in range(attempts):
        try:
            return call()
        except Transient:
            if attempt == attempts - 1:
                raise
            sleep(wait * 2 ** attempt)


class Provider:
    name = ""
    env_key = ""

    def __init__(self, store, cap, transport=http_json):
        self.store, self.cap, self.transport = store, cap, transport
        self.key = os.environ.get(self.env_key, "")

    def ready(self):
        return bool(self.key)

    def spend(self, units, domain=""):
        with self.store.lock:  # check and charge together, so parallel calls cannot overshoot the cap
            if self.store.spent(self.name) + units > self.cap:
                raise OverBudget(f"{self.name} cap of {self.cap:g} reached")
            self.store.charge(self.name, units, domain)

    def call(self, method, url, headers, body=None):
        if not self.key:
            raise NoKey(f"{self.env_key} is not set")
        return retry(lambda: self.transport(method, url, headers, body))


class Exa(Provider):
    name, env_key = "exa", "EXA_API_KEY"

    def companies(self, query, limit=100):
        """Companies matching a plain-language description. One request is one unit of spend."""
        self.spend(1)
        data = self.call("POST", "https://api.exa.ai/search", {"x-api-key": self.key}, {
            "query": query, "type": "auto", "category": "company", "numResults": min(limit, 100),
            "contents": {"highlights": True}})
        found = []
        for result in data.get("results", []):
            domain = urllib.parse.urlsplit(result.get("url", "")).netloc.lower().removeprefix("www.")
            entity = next((e.get("properties", {}) for e in result.get("entities") or [] if e.get("type") == "company"), {})
            if domain:
                found.append({"domain": domain, "name": entity.get("name") or result.get("title") or domain,
                              "employees": (entity.get("workforce") or {}).get("total"),
                              "hq_country": (entity.get("headquarters") or {}).get("country") or ""})
        return found


class Apollo(Provider):
    name, env_key = "apollo", "APOLLO_API_KEY"
    base = "https://api.apollo.io/api/v1"

    def _headers(self):
        return {"X-Api-Key": self.key}

    def company(self, domain):
        self.spend(1, domain)
        query = urllib.parse.urlencode({"domain": domain})
        org = self.call("GET", f"{self.base}/organizations/enrich?{query}", self._headers()).get("organization") or {}
        return {"name": org.get("name") or "", "employees": org.get("estimated_num_employees") or 0,
                "hq_country": org.get("country") or "", "hq_city": org.get("city") or "", "hq_state": org.get("state") or "",
                "parent": (org.get("owned_by_organization") or {}).get("name") or "",
                "linkedin_id": str(org.get("linkedin_uid") or ""),
                "description": org.get("short_description") or ""}

    def people(self, domain, titles, limit=10):
        """People at a company by title. The search itself costs no credits and returns no emails."""
        data = self.call("POST", f"{self.base}/mixed_people/api_search", self._headers(), {
            "q_organization_domains_list": [domain], "person_titles": titles, "include_similar_titles": True,
            "page": 1, "per_page": limit})
        return [{"id": person.get("id"), "first_name": person.get("first_name") or "",
                 "last_name": person.get("last_name") or "", "title": person.get("title") or ""}
                for person in data.get("people", []) if person.get("id")]

    def reveal(self, domain, person_id="", first_name="", last_name=""):
        """Work email and current employer for one person, by Apollo id or by name and company domain."""
        self.spend(1, domain)
        who = {"id": person_id} if person_id else {"first_name": first_name, "last_name": last_name, "domain": domain}
        person = self.call("POST", f"{self.base}/people/match", self._headers(),
                           {**who, "reveal_personal_emails": False}).get("person") or {}
        org = person.get("organization") or {}
        return {"email": (person.get("email") or "").lower(), "first_name": person.get("first_name") or "",
                "last_name": person.get("last_name") or "", "title": person.get("title") or "",
                "linkedin_url": person.get("linkedin_url") or "",
                "employer_domain": (org.get("primary_domain") or "").lower()}


class BounceBan(Provider):
    name, env_key = "bounceban", "BOUNCEBAN_API_KEY"

    def verify(self, email, domain=""):
        self.spend(1, domain)
        query = urllib.parse.urlencode({"email": email})
        data = self.call("GET", f"https://api-waterfall.bounceban.com/v1/verify/single?{query}", {"Authorization": self.key})
        return {"result": data.get("result") or "unknown", "score": data.get("score", -1),
                "is_role": bool(data.get("is_role")), "is_free": bool(data.get("is_free")),
                "is_disposable": bool(data.get("is_disposable")), "is_accept_all": bool(data.get("is_accept_all"))}
