# Import fitment from a file
last-checked: 2026-12-31

Upload a CSV file to declare what many products fit in one go.

## How it works
- **Check the file**: the file is read and each row is matched to one of your products by SKU and to the items of the fitment tree. Nothing reaches your products yet.
- The check runs in the background: reload the page to see the report.
- Read the report: it lists the rows the file refused, the rows that need review and the products that applying would change or skip.
- **Apply the file**: only then is the fitment of the products written. A product with a row that needs review is skipped as a whole.

## Good to know
- Replacing swaps the fitment of each product in the file; adding keeps what is there and adds the new rows.
- A large file is applied in the background: reload the page to see the result.
- A file can be applied only once.
