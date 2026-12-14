from django.apps import AppConfig


class CatalogConfig(AppConfig):
    name = "apps.catalog"
    label = "catalog"

    # Audit policy (SEC.4, docs/dev/audit-trail.md).
    # Every write goes through the audited services: prices (CAT.1), edits (CAT.12),
    # duplicates to another vendor (CAT.14), URL changes (CAT.5: services.sync_product_slug and
    # services.record_old_slugs).
    # CAT.6: redirects through services.save_redirect, delete_redirect and import_redirects.
    # CAT.20: brands, import batches and manufacturers through catalog.brands (proposals, review,
    # merge, staff edits).
    audited_models = (
        "product",
        "variant",
        "slughistory",
        "redirect",
        "brand",
        "brandbatch",
        "manufacturer",
        "productimage",
        # CAT.16: bundle terms and components, written by catalog.bundle_services.
        "bundle",
        "bundlecomponent",
    )
    unaudited_models = {
        "pricehistory": "append-only record of price settings; every one is written by the audited "
        "price services (set_product_price, set_variant_price) in the same transaction",
        "producttranslation": "storefront texts under the translation workflow",
        "varianttranslation": "storefront texts under the translation workflow",
        # CAT.13: written only by a database trigger on SKU renames, which services audit.
        "skualias": "SKU rename history written by a database trigger; renames through "
        "services.rename_product_sku and rename_variant_sku are audited",
        # CAT.2: platform navigation data, no money, access or legal facts.
        "category": "navigation structure (category tree); no money, access or legal facts",
        "categorytranslation": "storefront texts under the translation workflow",
        "taxonomy": "navigation configuration (which taxonomies exist and how they behave)",
        "taxonomytranslation": "storefront texts under the translation workflow",
        "term": "navigation structure (taxonomy terms)",
        "termtranslation": "storefront texts under the translation workflow",
        "brandtranslation": "storefront texts under the translation workflow",
        # CAT.3: attribute catalogue (platform data) and what products and variants say of it.
        "attribute": "attribute catalogue (codes, kinds, units); no money, access or legal facts",
        "attributetranslation": "storefront texts under the translation workflow",
        "attributevalue": "values of a choice attribute and their order; no money or access",
        "attributevaluetranslation": "storefront texts under the translation workflow",
        # CAT.4: the gallery is audited by `catalog.media`; texts follow the translation workflow.
        "productimagetranslation": "alt text and captions under the translation workflow; "
        "changes through media.set_text are audited",
        "productattribute": "catalog content describing a product; creation with variants is "
        "audited by services.create_product",
        "variantoption": "which value a variant takes on an axis; created and audited by "
        "services.create_product",
    }

    def ready(self) -> None:
        from apps.core import media_ai_origin
        from apps.core.public_cache import purge_on_change, register_boundary
        from apps.vendors.services import consumer_phone_publish_messages

        from . import media, signals  # noqa: F401  (signals connects the CAT.14 upsell guard)
        from .bundle_services import bundle_publication_messages
        from .models import (
            PriceHistory,
            Product,
            ProductImage,
            ProductImageTranslation,
            ProductTranslation,
            Variant,
            VariantTranslation,
        )
        from .publishing import register_publication_check
        from .services import next_sale_boundary
        from .taxonomy import Brand

        # SEO.6 2b: a shown price (and the name, stock, sale) must never be stale.
        purge_on_change(Product, "product")
        purge_on_change(Variant, "variant")
        # Rows a product page shows next to the price: texts, the price record, the gallery, brand.
        purge_on_change(ProductTranslation, "product text")
        purge_on_change(VariantTranslation, "variant text")
        purge_on_change(PriceHistory, "price history")
        purge_on_change(ProductImage, "product image")
        purge_on_change(ProductImageTranslation, "product image text")
        purge_on_change(Brand, "brand")
        # A sale starts and ends with no write: the page cache expires a page at that moment.
        register_boundary(next_sale_boundary)

        # CMP.41 follow-up (owner decision 2026-11-19): a seller to consumers needs a phone
        # before its products go live. The rule is the vendors app's; the catalog registers it.
        register_publication_check("bundle", bundle_publication_messages)
        register_publication_check(
            "vendor_phone", lambda product: consumer_phone_publish_messages(product.vendor)
        )

        # CMP.8: the Wagtail image form (apps.core, below the catalog) changes a library image's AI
        # origin through the audited service: editors raise it, platform staff lower it.
        media_ai_origin.register(
            setter=media.set_media_ai_origin, may_lower=media.may_lower_media_ai_origin
        )
