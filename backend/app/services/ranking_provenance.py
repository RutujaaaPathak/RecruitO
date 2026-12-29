# RecruitO ranking — offline signing and verification. Only public keys on the API.
import hashlib
import json
import os
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey


def public(role):
    key = serialization.load_pem_public_key(Path(os.environ["RECRUITO_" + role + "_PUBLIC_KEY"]).read_bytes())
    if not isinstance(key, Ed25519PublicKey):
        raise ValueError("Expected an Ed25519 public key")
    return key


def private(path):
    key = serialization.load_pem_private_key(Path(path).read_bytes(), password=None)
    if not isinstance(key, Ed25519PrivateKey):
        raise ValueError("Expected an Ed25519 signing key")
    return key


def message(purpose, digest):
    return ("RecruitO/v1/" + purpose + "/" + digest).encode("ascii")


def attest(data, key):
    digest = hashlib.sha256(data).hexdigest()
    return {"sha256": digest, "signature": key.sign(message("reviews", digest)).hex()}


def verify_reviews(proof):
    try:
        public("REVIEWS").verify(bytes.fromhex(proof["signature"]), message("reviews", proof["sha256"]))
    except (InvalidSignature, KeyError, TypeError, OSError, ValueError) as exc:
        raise ValueError("Missing or untrusted review signature") from exc


def reviewed_file(path):
    data = path.read_bytes()
    proof = json.loads(Path(str(path) + ".proof.json").read_bytes())
    verify_reviews(proof)
    if hashlib.sha256(data).hexdigest() != proof["sha256"]:
        raise ValueError("Review file changed after export")
    return [json.loads(line) for line in data.splitlines()], proof


def verify_release(payload, path, version):
    verify_reviews(payload.get("reviews"))
    release = public("RELEASE")
    if release.public_bytes_raw() == public("REVIEWS").public_bytes_raw():
        raise ValueError("Use separate review and release keys")
    try:
        release.verify(Path(str(path) + ".approval").read_bytes(), message("deployment",version))
    except (InvalidSignature, OSError) as exc:
        raise ValueError("Unapproved model") from exc
