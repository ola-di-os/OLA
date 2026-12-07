from dataclasses import dataclass
import hashlib
import json
import os
import re

from .igor_evidence_verifier import verify_chain, trusted_record, is_privileged_type
from .hashchain import canonical_json
from .invoice_contract import detect_multiple_vat_rates, source_value_supported


@dataclass(frozen=True)
class IgorVerification:
    status: str
    reason: str
    checks: dict
    evidence_ids: tuple[str, ...] = ()


class IgorVerifier:
    """Independent verifier for NINA/OLA evidence.

    Igor does not trust a caller-provided status. It derives its terminal
    classification from the supplied records and expected provenance/outcome.
    """

    def _verify_invoice_business_result(self, result, context):
        from datetime import date
        from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
        from .document_store import (
            DocumentStoreError, get_invoice_document, find_duplicate_invoice_number,
        )

        if not isinstance(result, dict) or result.get("schema") != "ola.invoice-business-result.v1":
            raise ValueError("business result schema is invalid")
        if result.get("service_id") != "invoice.verify" or result.get("service_version") != "1.0.0":
            raise ValueError("service identifier or version mismatch")
        if result.get("payment_action") != "NONE":
            raise ValueError("invoice result must not authorize payment")

        document = result.get("document")
        if not isinstance(document, dict):
            raise ValueError("source document metadata is missing")
        if (
            document.get("document_id") != context.get("document_id")
            or document.get("sha256") != context.get("document_sha256")
        ):
            raise ValueError("source document identifier or digest mismatch")
        model = result.get("model")
        provider = model.get("provider") if isinstance(model, dict) else None
        expected_response_id_kind = (
            "derived_response_fingerprint"
            if provider == "ollama"
            else "fixture_fingerprint"
            if provider == "fixture"
            else "provider_response_id"
        )
        if (
            not isinstance(model, dict)
            or not (
                model.get("invocation_type") == "real_llm"
                or (
                    os.getenv("OLA_INVOICE_SPIKE_MOCK") == "1"
                    and model.get("invocation_type") == "test_mock"
                    and model.get("provider") == "fixture"
                )
            )
            or model.get("profile_sha256") != context.get("model_profile_sha256")
            or not isinstance(model.get("provider"), str) or not model["provider"].strip()
            or not isinstance(model.get("model"), str) or not model["model"].strip()
            or not isinstance(model.get("response_id"), str) or not model["response_id"].strip()
            or model.get("response_id_kind") != expected_response_id_kind
            or not isinstance(model.get("prompt_sha256"), str)
            or not re.fullmatch(r"[0-9a-f]{64}", model["prompt_sha256"])
            or not isinstance(model.get("output_sha256"), str)
            or not re.fullmatch(r"[0-9a-f]{64}", model["output_sha256"])
        ):
            raise ValueError("real Model A provenance is incomplete")

        try:
            stored = get_invoice_document(
                context["tenant_id"], context["requester_id"],
                context["document_id"], context["document_sha256"],
            )
        except (DocumentStoreError, KeyError) as exc:
            raise ValueError("source PDF could not be independently reopened: " + str(exc)) from None
        if (
            document.get("page_count") != len(stored["pages"])
            or document.get("storage_version") != stored["metadata"].get("storage_version")
            or document.get("storage_version") != context.get("document_storage_version")
        ):
            raise ValueError("source PDF version or page count mismatch")

        invoice = result.get("invoice")
        calculations = result.get("calculations")
        if not isinstance(invoice, dict) or not isinstance(calculations, dict):
            raise ValueError("invoice fields or calculations are missing")
        independent_findings = []
        independent_unresolved = []
        currency = invoice.get("currency")
        if not isinstance(currency, str) or not currency.strip():
            independent_unresolved.append("missing or invalid field:currency")
        elif not re.fullmatch(r"[A-Z]{3}", currency):
            independent_findings.append("currency is not a three-letter uppercase code")
        if invoice.get("invoice_date") is not None:
            if not isinstance(invoice["invoice_date"], str):
                independent_unresolved.append("invoice date is malformed")
            else:
                try:
                    parsed_invoice_date = date.fromisoformat(invoice["invoice_date"])
                    if parsed_invoice_date > date.today():
                        independent_findings.append("invoice date is in the future")
                except ValueError:
                    independent_findings.append("invoice date is not a valid ISO date")

        def amount(value):
            if not isinstance(value, str):
                return None
            try:
                parsed = Decimal(value)
            except InvalidOperation:
                return None
            return parsed if parsed.is_finite() else None

        net = amount(invoice.get("net_amount"))
        rate = amount(invoice.get("vat_rate_percent"))
        vat = amount(invoice.get("vat_amount"))
        gross = amount(invoice.get("gross_amount"))
        amounts_complete = all(value is not None for value in (net, rate, vat, gross))
        if not amounts_complete:
            independent_unresolved.append("one or more monetary values are missing or invalid decimal strings")
        if amounts_complete:
            if rate < Decimal("0") or rate > Decimal("100"):
                independent_findings.append(
                    "VAT rate is outside the supported 0 to 100 percent calculation range"
                )
            else:
                expected_vat = (net * rate / Decimal("100")).quantize(
                    Decimal("0.01"), rounding=ROUND_HALF_UP
                )
                expected_gross = (net + expected_vat).quantize(
                    Decimal("0.01"), rounding=ROUND_HALF_UP
                )
                vat_matches = expected_vat == vat.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                gross_matches = expected_gross == gross.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                if (
                    calculations.get("expected_vat_amount") != format(expected_vat, ".2f")
                    or calculations.get("expected_gross_amount") != format(expected_gross, ".2f")
                    or calculations.get("arithmetic_matches") is not bool(vat_matches and gross_matches)
                ):
                    raise ValueError("reported VAT/gross calculation does not match independent recomputation")
                if not vat_matches:
                    independent_findings.append("reported VAT amount differs from independent recomputation")
                if not gross_matches:
                    independent_findings.append("reported gross amount differs from independent recomputation")

        if detect_multiple_vat_rates(stored["pages"]):
            independent_unresolved.append("multiple VAT rates are not supported by invoice service v1")

        source_refs = result.get("source_refs")
        if not isinstance(source_refs, list) or not source_refs:
            raise ValueError("source field citations are missing")
        required_values = {
            "invoice_number": invoice.get("invoice_number"),
            "supplier_name": invoice.get("supplier_name"),
            "currency": invoice.get("currency"),
            "net_amount": invoice.get("net_amount"),
            "vat_rate_percent": invoice.get("vat_rate_percent"),
            "vat_amount": invoice.get("vat_amount"),
            "gross_amount": invoice.get("gross_amount"),
        }
        if invoice.get("invoice_date") is not None:
            required_values["invoice_date"] = invoice["invoice_date"]
        required_fields = {
            field for field, value in required_values.items()
            if isinstance(value, str) and value.strip()
        }
        cited_fields = set()
        line_references = {}
        for reference in source_refs:
            if not isinstance(reference, dict):
                raise ValueError("source citation is malformed")
            page_number = reference.get("page")
            quote = reference.get("quote")
            field = reference.get("field")
            if (
                not isinstance(page_number, int) or isinstance(page_number, bool)
                or page_number < 1 or page_number > len(stored["pages"])
                or not isinstance(quote, str) or not quote.strip()
                or not isinstance(field, str)
            ):
                raise ValueError("source citation fields are invalid")
            normalized_page = " ".join(stored["pages"][page_number - 1].split())
            normalized_quote = " ".join(quote.split())
            if normalized_quote not in normalized_page:
                raise ValueError("source citation quote does not resolve against the original PDF")
            if field in required_fields:
                value = required_values[field]
                if not source_value_supported(value, quote):
                    raise ValueError("source citation does not support extracted value for " + field)
                cited_fields.add(field)
            line_references[field] = normalized_quote
        if not required_fields.issubset(cited_fields):
            raise ValueError("one or more extracted fields lack source citations")

        for field in ("invoice_number", "supplier_name"):
            value = invoice.get(field)
            if not isinstance(value, str) or not value.strip():
                independent_unresolved.append("missing or invalid field:" + field)

        if isinstance(invoice.get("currency"), str):
            line_currency_codes = {
                code
                for field, quote in line_references.items()
                if field.startswith("line_item_")
                for code in re.findall(r"\b(?:EUR|PLN|USD|GBP)\b", quote)
            }
            if any(code != invoice["currency"] for code in line_currency_codes):
                independent_findings.append("line item currency differs from invoice currency")

        invoice_number = invoice.get("invoice_number")
        if isinstance(invoice_number, str) and invoice_number.strip():
            duplicate_state = find_duplicate_invoice_number(
                context["tenant_id"], context["requester_id"],
                context["document_id"], invoice_number,
            )
            if duplicate_state is True:
                independent_unresolved.append("invoice number appears in another stored source document")
            elif duplicate_state is None:
                independent_unresolved.append("duplicate invoice scan could not be completed")

        inconsistencies = result.get("inconsistencies")
        unresolved = result.get("unresolved_items")
        if (
            not isinstance(inconsistencies, list)
            or not all(isinstance(item, str) for item in inconsistencies)
            or not isinstance(unresolved, list)
            or not all(isinstance(item, str) for item in unresolved)
        ):
            raise ValueError("invoice findings are malformed")

        line_items = invoice.get("line_items")
        if not isinstance(line_items, list):
            raise ValueError("invoice line items are malformed")
        if not line_items and not unresolved:
            raise ValueError("invoice line items are missing without an unresolved finding")
        line_totals = [Decimal("0"), Decimal("0"), Decimal("0")]
        complete_lines = bool(line_items)
        for index, line in enumerate(line_items, start=1):
            if not isinstance(line, dict):
                raise ValueError("invoice line item is malformed")
            line_amounts = [
                amount(line.get("net_amount")),
                amount(line.get("vat_amount")),
                amount(line.get("gross_amount")),
            ]
            description = line.get("description")
            if (
                any(value is None for value in line_amounts)
                or not isinstance(description, str) or not description.strip()
            ):
                complete_lines = False
                continue
            reference = line_references.get("line_item_" + str(index))
            if reference is None:
                raise ValueError("invoice line item lacks a source citation")
            if not isinstance(description, str) or " ".join(description.split()).casefold() not in reference.casefold():
                raise ValueError("line-item citation does not support extracted description")
            for value in [line.get("net_amount"), line.get("vat_amount"), line.get("gross_amount")]:
                if not isinstance(value, str) or not source_value_supported(value, reference):
                    raise ValueError("line-item citation does not support extracted amount")
            expected_line_gross = (line_amounts[0] + line_amounts[1]).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )
            if expected_line_gross != line_amounts[2].quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            ):
                independent_findings.append(
                    "line item " + str(index) + " gross does not equal net plus VAT"
                )
            for position, value in enumerate(line_amounts):
                line_totals[position] += value
        if line_items and not complete_lines and "one or more line items have incomplete monetary fields" not in unresolved:
            raise ValueError("invoice result omits the independently required incomplete-line finding")
        if complete_lines and amounts_complete:
            targets = (net, vat, gross)
            if any(
                line_totals[position].quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                != targets[position].quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                for position in range(3)
            ):
                independent_findings.append("line-item totals do not match invoice totals")

        if set(independent_findings) != set(inconsistencies):
            raise ValueError("reported invoice inconsistencies do not match independent findings")
        if not set(independent_unresolved).issubset(set(unresolved)):
            raise ValueError("reported unresolved items omit independently detected missing fields")
        expected_status = (
            "DISCREPANCY" if inconsistencies
            else "UNRESOLVED" if unresolved
            else "CONSISTENT"
        )
        if result.get("verification_status") != expected_status:
            raise ValueError("invoice verification status does not match its findings")

    def verify_records(self, records, expected_commit, expected_task, expected_result, expected_provider=None, expected_model=None, expected_run_id=None, expected_context=None):
        if not records:
            return IgorVerification("UNKNOWN", "missing evidence", {"chain": False})

        chain_ok, chain_reason = verify_chain(records)
        checks = {"chain": chain_ok}
        if not chain_ok:
            return IgorVerification("BLOCK", chain_reason, checks)

        # Only server-bound privileged records can authenticate an execution.
        # V1 hashes remain readable, but not trustworthy execution provenance.
        scoped_records = []
        for record in records:
            if not is_privileged_type(record.get("record_type")):
                continue
            payload = json.loads(record["payload_json"])
            if not isinstance(payload, dict):
                return IgorVerification("BLOCK", "malformed privileged event", checks)
            if expected_run_id is not None and payload.get("run_id") != expected_run_id:
                continue
            if not trusted_record(record):
                return IgorVerification("BLOCK", "legacy or untrusted execution evidence", checks)
            scoped_records.append(record)
        payloads = [json.loads(record["payload_json"]) for record in scoped_records]
        if not payloads:
            return IgorVerification("UNKNOWN", "missing current-run evidence", checks)
        # Only the actual runtime-source event families bind a run to code.
        # Arbitrary metadata fields on workflow, revenue, or payment records
        # must not turn those records into source-provenance claims.
        source_provenance_records = [
            (record, payload)
            for record, payload in zip(scoped_records, payloads)
            if (
                isinstance(record.get("record_type"), str)
                and record.get("record_type").startswith(("provenance.", "agent."))
            )
        ]
        checks["commit"] = (
            bool(expected_commit)
            and bool(source_provenance_records)
            and all(
                payload.get("commit") == expected_commit
                for _, payload in source_provenance_records
            )
        )
        if not checks["commit"]:
            return IgorVerification("BLOCK", "commit provenance mismatch", checks)

        # Task and result must be bound by the same current-run source record.
        # Unrelated workflow/revenue/payment records cannot satisfy either claim.
        source_payloads = [payload for _, payload in source_provenance_records]
        expected_task_digest = hashlib.sha256(expected_task.encode("utf-8")).hexdigest()
        expected_result_digest = (
            hashlib.sha256(canonical_json(expected_result).encode("utf-8")).hexdigest()
            if isinstance(expected_result, dict) else None
        )

        def task_matches(payload):
            return (
                payload.get("task") == expected_task
                or payload.get("task_digest") == expected_task_digest
                or payload.get("task_hash") == expected_task_digest
            )

        def result_matches(payload):
            if expected_result_digest is not None:
                return (
                    payload.get("business_result_sha256") == expected_result_digest
                    or payload.get("result_sha256") == expected_result_digest
                    or payload.get("result") == expected_result
                    or payload.get("tool_output") == expected_result
                )
            return (
                str(payload.get("result")) == str(expected_result)
                or str(payload.get("tool_output")) == str(expected_result)
            )

        matching_task = any(task_matches(payload) for payload in source_payloads)
        checks["task"] = matching_task
        checks["task_binding"] = "sha256_commitment" if any(
            payload.get("task_digest") == expected_task_digest
            or payload.get("task_hash") == expected_task_digest
            for payload in source_payloads
        ) else "plaintext_match" if matching_task else "missing"
        if not matching_task:
            return IgorVerification("BLOCK", "task mismatch", checks)

        matching_result = any(result_matches(payload) for payload in source_payloads)
        checks["result"] = matching_result
        if not matching_result:
            return IgorVerification("BLOCK", "result mismatch", checks)

        checks["task_result_binding"] = any(
            task_matches(payload) and result_matches(payload)
            for payload in source_payloads
        )
        if not checks["task_result_binding"]:
            return IgorVerification("BLOCK", "task/result binding mismatch", checks)

        if expected_context is not None:
            required_context_keys = {
                "tenant_id", "order_id", "execution_job_id", "request_hash",
                "task_hash", "requester_id", "service_id", "service_version",
                "document_id", "document_sha256", "document_storage_version",
                "model_profile_sha256",
            }
            if (
                not isinstance(expected_context, dict)
                or set(expected_context) != required_context_keys
                or not all(isinstance(value, str) and value for value in expected_context.values())
            ):
                return IgorVerification("BLOCK", "paid service execution context is incomplete or invalid", checks)
            binding_context = {
                key: value for key, value in expected_context.items()
                if key != "tenant_id"
            }
            tenant_scope_ok = bool(source_provenance_records) and all(
                record.get("tenant_id") == expected_context.get("tenant_id")
                for record, _payload in source_provenance_records
            )
            request_digest = hashlib.sha256(expected_task.encode("utf-8")).hexdigest()
            if (
                expected_context.get("request_hash") != request_digest
                or expected_context.get("task_hash") != request_digest
            ):
                return IgorVerification("BLOCK", "paid request digest does not match the canonical task", checks)
            checks["service_context"] = tenant_scope_ok and any(
                task_matches(payload)
                and result_matches(payload)
                and all(payload.get(key) == value for key, value in binding_context.items())
                for record, payload in source_provenance_records
            )
            if not checks["service_context"]:
                return IgorVerification("BLOCK", "paid service identifiers are not bound to the task and result", checks)
            if expected_result_digest is None:
                return IgorVerification("BLOCK", "paid service result must be a structured object", checks)
            checks["business_result_digest"] = any(
                payload.get("business_result_sha256") == expected_result_digest
                for payload in source_payloads
            )
            if not checks["business_result_digest"]:
                return IgorVerification("BLOCK", "business result digest is not bound to trusted evidence", checks)
            if expected_context.get("service_id") == "invoice.verify":
                try:
                    self._verify_invoice_business_result(expected_result, expected_context)
                except (ValueError, TypeError, KeyError, ArithmeticError) as exc:
                    checks["invoice_business_result"] = False
                    return IgorVerification("BLOCK", "invoice business result rejected: " + str(exc), checks)
                checks["invoice_business_result"] = True

        # Provider/model checks use the aggregate runtime attestation and
        # agent events that actually carry invocation metadata. An agent event
        # without those fields still binds its source commit above.
        runtime_provenance_payloads = [
            payload
            for record, payload in zip(scoped_records, payloads)
            if (
                record.get("record_type") == "provenance.runtime"
                or (
                    isinstance(record.get("record_type"), str)
                    and record.get("record_type").startswith("agent.")
                    and any(
                        key in payload
                        for key in ("provider", "model", "invocation_type", "response_ids")
                    )
                )
            )
        ]
        if expected_provider is not None:
            expected_invocation_type = (
                "test_mock" if os.getenv("OLA_INVOICE_SPIKE_MOCK") == "1"
                and expected_provider == "fixture" else "real_llm"
            )
            checks["provider"] = bool(runtime_provenance_payloads) and all(
                payload.get("provider") == expected_provider
                and payload.get("invocation_type") == expected_invocation_type
                for payload in runtime_provenance_payloads
            )
            if not checks["provider"]:
                return IgorVerification("BLOCK", "provider provenance mismatch", checks)
            if expected_provider != "local":
                response_ids = []
                for payload in runtime_provenance_payloads:
                    candidate_ids = payload.get("response_ids", [])
                    if (
                        not isinstance(candidate_ids, list)
                        or any(
                            not isinstance(response_id, str) or not response_id.strip()
                            for response_id in candidate_ids
                        )
                        or len(candidate_ids) != len(set(candidate_ids))
                    ):
                        return IgorVerification(
                            "BLOCK", "malformed real LLM response ids", checks
                        )
                    response_ids.extend(candidate_ids)
                if not response_ids:
                    return IgorVerification("BLOCK", "real LLM response ids missing", checks)
                checks["response_ids"] = True
        if expected_model is not None:
            checks["model"] = bool(runtime_provenance_payloads) and all(
                payload.get("model") == expected_model
                for payload in runtime_provenance_payloads
            )
            if not checks["model"]:
                return IgorVerification("BLOCK", "model provenance mismatch", checks)

        checks["evidence"] = True
        evidence_ids = tuple(record.get("id") for record in scoped_records if record.get("id"))
        return IgorVerification("VERIFIED", "independent verification passed", checks, evidence_ids)
