"""Business rules for resource listings."""
from models import category as category_model
from models import resource as resource_model
from services import upload_service
from utils.validators import validate_resource

ACTIVE_REQUEST_STATUSES = ("pending", "accepted")
SYSTEM_MANAGED_AVAILABILITY = ("reserved", "lent")


class ResourceError(Exception):
    """Base class; `status` is the HTTP status the route should use."""
    status = 400


class ResourceNotFound(ResourceError):
    status = 404


class ResourcePermissionDenied(ResourceError):
    status = 403


class ResourceStateError(ResourceError):
    """The action is not allowed in the listing's current state."""
    status = 409


class ResourceValidationError(ResourceError):
    def __init__(self, errors):
        super().__init__("; ".join(errors.values()))
        self.errors = errors


def category_ids():
    return {c["category_id"] for c in category_model.get_all()}


def is_visible_to(resource, user):
    """Public visibility rule for the details page."""
    if resource is None:
        return False
    if user is not None and resource["owner_id"] == user["user_id"]:
        # owners can still see listings an admin deactivated, but not ones they removed
        return not (resource["is_active"] == 0
                    and resource["deactivated_reason"] == resource_model.OWNER_REMOVED_REASON)
    if user is not None and user["role"] == "admin":
        return True
    return resource["is_active"] == 1 and resource["owner_status"] == "active"


def get_owned_resource(resource_id, user):
    """Load a listing the user may manage, or raise."""
    resource = resource_model.get_by_id(resource_id)
    if resource is None or (resource["is_active"] == 0
                            and resource["deactivated_reason"] == resource_model.OWNER_REMOVED_REASON):
        raise ResourceNotFound("Listing not found.")
    if resource["owner_id"] != user["user_id"]:
        raise ResourcePermissionDenied("You can only manage your own listings.")
    return resource


def _validate(form):
    data, errors = validate_resource(form, category_ids())
    if errors:
        raise ResourceValidationError(errors)
    return data


def _store_image(image_file):
    try:
        return upload_service.save_resource_image(image_file)
    except upload_service.ImageValidationError as exc:
        raise ResourceValidationError({"image": str(exc)}) from exc


def create_resource(user, form, image_file):
    """Validate and create a listing for `user`. Returns the new resource_id."""
    data = _validate(form)
    image_name = _store_image(image_file) if upload_service.has_upload(image_file) else None
    try:
        return resource_model.create(user["user_id"], data, image_name)
    except Exception:
        upload_service.delete_resource_image(image_name)  # do not leave orphan files
        raise


def update_resource(user, resource_id, form, image_file, remove_image=False):
    resource = get_owned_resource(resource_id, user)
    data = _validate(form)

    active_requests = resource_model.count_requests(resource_id, ACTIVE_REQUEST_STATUSES)
    if active_requests and data["transaction_type"] != resource["transaction_type"]:
        raise ResourceValidationError({
            "transaction_type": "You cannot change the sharing type while requests are pending or accepted."
        })

    # reserved/lent are controlled by the request workflow; the owner cannot override them
    if resource["availability_status"] in SYSTEM_MANAGED_AVAILABILITY:
        availability = resource["availability_status"]
    else:
        availability = data["availability_status"]

    new_image = _store_image(image_file) if upload_service.has_upload(image_file) else None
    if new_image:
        image_name = new_image
    elif remove_image:
        image_name = None
    else:
        image_name = resource["image_path"]

    try:
        resource_model.update(resource_id, user["user_id"], data, image_name, availability)
    except Exception:
        upload_service.delete_resource_image(new_image)
        raise
    if resource["image_path"] and resource["image_path"] != image_name:
        upload_service.delete_resource_image(resource["image_path"])
    return resource_id


def delete_resource(user, resource_id):
    """Delete a listing. Returns 'deleted' (row removed) or 'removed' (soft delete, history kept)."""
    resource = get_owned_resource(resource_id, user)
    if resource["availability_status"] in SYSTEM_MANAGED_AVAILABILITY:
        raise ResourceStateError("This listing is part of an ongoing transaction and cannot be deleted yet.")
    if resource_model.count_requests(resource_id, ACTIVE_REQUEST_STATUSES):
        raise ResourceStateError(
            "This listing has pending or accepted requests. Respond to them before deleting it."
        )

    if resource_model.count_requests(resource_id) or resource_model.count_transactions(resource_id):
        resource_model.soft_delete(resource_id, user["user_id"])  # keep history for the other party
        return "removed"

    resource_model.hard_delete(resource_id, user["user_id"])
    upload_service.delete_resource_image(resource["image_path"])
    return "deleted"
