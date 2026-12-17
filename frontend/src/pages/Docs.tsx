import { useState } from 'react'
import { useAuth } from '../api/auth'
import { ROLE_LABEL } from '../lib/permissions'
import type { Role } from '../types'

/*
 * The Documentation tab. KEEP THIS FILE IN STEP WITH THE APP: when something people can see changes,
 * edit the section it belongs to.
 */
const Box = ({ x, y, w = 130, h = 40, t, c = '#e8eefc' }: { x: number; y: number; w?: number; h?: number; t: string; c?: string }) => (
  <g><rect x={x} y={y} width={w} height={h} rx={8} fill={c} stroke="#2457d6" strokeOpacity=".4" /><text x={x + w / 2} y={y + h / 2 + 4} textAnchor="middle" fontSize="12" fill="#1a1d23">{t}</text></g>
)
const Arrow = ({ x1, y1, x2, y2 }: { x1: number; y1: number; x2: number; y2: number }) => <line x1={x1} y1={y1} x2={x2} y2={y2} stroke="#6b7280" strokeWidth="1.5" markerEnd="url(#ah)" />
const Defs = () => <defs><marker id="ah" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto"><path d="M0,0 L8,4 L0,8 z" fill="#6b7280" /></marker></defs>

function Status() {
  return (
    <svg viewBox="0 0 700 150" role="img" aria-label="Asset status flow and software license statuses" style={{ width: '100%', maxWidth: 700 }}><Defs />
      <Box x={10} y={55} w={100} t="Available" c="#e3f5ea" /><Box x={160} y={55} w={100} t="Assigned" /><Box x={310} y={55} w={100} t="In Use" />
      <Box x={460} y={10} w={110} t="Under Repair" c="#fdf1dc" /><Box x={450} y={100} w={130} t="Active / Inactive" c="#e3f5ea" /><Box x={600} y={55} w={90} t="Disposed" c="#eef0f2" />
      <Arrow x1={110} y1={75} x2={160} y2={75} /><Arrow x1={260} y1={75} x2={310} y2={75} /><Arrow x1={410} y1={65} x2={460} y2={35} /><Arrow x1={570} y1={35} x2={605} y2={58} /><Arrow x1={570} y1={120} x2={605} y2={92} />
    </svg>
  )
}
function Flow() {
  return (
    <svg viewBox="0 0 700 90" role="img" aria-label="Bulk import steps" style={{ width: '100%', maxWidth: 700 }}><Defs />
      <Box x={5} y={25} w={120} t="1 Download template" /><Box x={150} y={25} w={110} t="2 Fill the sheets" /><Box x={285} y={25} w={120} t="3 Pick project, upload" /><Box x={430} y={25} w={110} t="4 Review & fix" /><Box x={565} y={25} w={120} t="5 Import" c="#e3f5ea" />
      <Arrow x1={125} y1={45} x2={150} y2={45} /><Arrow x1={260} y1={45} x2={285} y2={45} /><Arrow x1={405} y1={45} x2={430} y2={45} /><Arrow x1={540} y1={45} x2={565} y2={45} />
    </svg>
  )
}
const Y = <span className="bd gr">Yes</span>, N = <span className="bd">No</span>
const MATRIX: [string, ...(typeof Y)[]][] = [
  ['View inventory, projects, vendors', Y, Y, Y, Y],
  ['Add / edit items', Y, Y, <span className="bd am">With approval</span>, N],
  ['See and enter Grant Numbers', Y, Y, N, N],
  ['See item and project / vendor attachments', Y, Y, Y, N],
  ['Vendor contracts and their documents', Y, Y, N, N],
  ['Remove documents', Y, N, N, N],
  ['Approve changes, edit Master data', Y, Y, N, N],
  ['Create user accounts', Y, N, N, N],
]
const ORDER: Role[] = ['admin', 'manager', 'oic', 'viewer']

const SECTIONS = ['Overview', 'Getting started', 'Ongoing management', 'Item fields', 'Roles & access'] as const
type Sec = (typeof SECTIONS)[number]
const ADD = ['Add one item', 'Bulk import'] as const
type Add = (typeof ADD)[number]
const MANAGE = ['License expiry', 'Contracts', 'Equipment documents', 'Stock take'] as const
type Manage = (typeof MANAGE)[number]

export default function Docs() {
  const [sec, setSec] = useState<Sec>('Overview'), [add, setAdd] = useState<Add>('Add one item'), [mg, setMg] = useState<Manage>('License expiry'), { user } = useAuth()
  return (
    <>
      <div className="hd"><div><h1>Documentation</h1><p className="mu">How Trackline works and how it is used. Signed in as {user ? ROLE_LABEL[user.role] : ''}.</p></div></div>
      <div className="tabs">{SECTIONS.map((s) => <button key={s} className={s === sec ? 'on' : ''} onClick={() => setSec(s)}>{s}</button>)}</div>

      {sec === 'Overview' && <>
        <div className="card docs"><h2>What Trackline is</h2>
          <p>Trackline is the company's register of IT assets, software licenses and spare parts. It holds one record for every item, so it is always clear what the item is, where it is kept, who is responsible for it, when its warranty or renewal ends, and what has happened to it since it was bought.</p>
          <p>The paperwork stays with the record: invoices and warranty documents on each item, and contracts on each vendor.</p>
        </div>
        <div className="card docs"><h2>The three kinds of item</h2>
          <h3>Assets</h3><p>Hardware and equipment such as laptops, servers and printers. Each physical unit has its own record and its own serial number.</p>
          <h3>Software licenses</h3><p>Software the company pays for. A license has a quantity and an expiry date, and Trackline raises an alert before it expires. The Grant Number is visible to admins and inventory managers only.</p>
          <h3>Spares and consumables</h3><p>Parts kept in stock, such as toner or cables. These are counted by quantity rather than one by one. Trackline flags a spare when the quantity reaches its threshold or falls below it.</p>
        </div>
        <div className="card docs"><h2>The life of an item</h2>
          <Status />
          <p>Assets use the statuses <b>Available</b>, <b>Assigned</b>, <b>In Use</b> and <b>Under Repair</b>. A software license is marked <b>Active</b> or <b>Inactive</b>; its expiry date raises renewal or expiry alerts. Every change is written to the item's history with the name of the person who made it and the time.</p>
          <h3>What Dispose means</h3>
          <p><b>Disposed</b> is the final status for an asset that has left service: sold, scrapped, written off or returned to the vendor. An available or under-repair asset can be disposed, and a remark is required. A software license that is no longer needed can be marked Inactive.</p>
          <p>Disposing does not delete anything. The record, its history, its documents and its audit trail all stay in the database. A disposed item no longer raises alerts, and it can still be found by filtering Inventory on the status Disposed.</p>
          <h3>Dispose or Deactivate?</h3>
          <p><b>Dispose</b> records what happened to the item. <b>Deactivate</b> only hides a record from the normal lists, for example one entered by mistake. Inactive records appear again under Show inactive and can be reactivated.</p>
        </div>
      </>}

      {sec === 'Getting started' && <>
        <div className="card docs"><h2>First-time setup by the administrator</h2>
          <p>The first admin account is created when the system is installed. The admin signs in with it and changes the password when asked. Setup then follows this order.</p>
          <h3>1. Fill in Master data</h3>
          <p>Under <b>Administration, Master data</b>, the admin adds the lists that the rest of the system draws from: Projects, Vendors, Sub systems, Sites, Client Reference Numbers and Departments. They appear as drop-downs on the item form and in the Excel template. A record that is already in use is made inactive rather than deleted: it stays on existing items but can no longer be chosen for new ones.</p>
          <h3>2. Add user accounts</h3>
          <ol>
            <li>Open <b>Administration, Users &amp; access</b> and choose to add a user.</li>
            <li>Enter the username and full name, choose the role and set a temporary password. The user is asked to change it at first sign-in.</li>
            <li>For an OIC/User, select the projects that person is responsible for. They only see items in those projects.</li>
          </ol>
          <p>Roles are described under Roles &amp; access. An admin can later change a role, assign other projects, reset a password or deactivate an account.</p>
          <h3>3. Add the inventory</h3>
          <p>Items are added either one at a time or in bulk from Excel. Which one to use depends on the situation:</p>
          <ul>
            <li><b>Add one item:</b> one or two items, or when documents are to be attached immediately.</li>
            <li><b>Bulk import:</b> ten or more items, or an existing spreadsheet that is being moved into Trackline.</li>
            <li><b>Correcting items that already exist:</b> open each item and use Edit item. An import cannot change existing items.</li>
          </ul>
          <p>The steps for each are below.</p>

          <div className="tabs" style={{ marginTop: 18 }}>{ADD.map((t) => <button key={t} className={t === add ? 'on' : ''} onClick={() => setAdd(t)}>{t}</button>)}</div>

        {add === 'Add one item' && <div className="sub"><h3>Adding a single item</h3>
          <p>This suits a single purchase, or when invoices need to be attached straight away.</p>
          <ol>
            <li>Open <b>Inventory</b> and select <b>+ Add item</b>. Choose Assets, Software licenses or Spares at the top of the form.</li>
            <li>Complete the fields marked *. These differ slightly by kind: an asset needs a model, part number, serial number and MSI Contract Reference; a license needs a quantity and expiry date; a spare needs an opening balance and threshold.</li>
            <li><b>Part number and Serial number cannot be blank.</b> Where an item has none, NA is entered.</li>
            <li>Sub system, Site and Client Reference Number are chosen from drop-downs. A missing value is added by an admin or inventory manager under Master data.</li>
            <li>Location is the room or rack, for example "Server room B, Rack 4". A software license has one optional Site/Location field.</li>
            <li>Projects are found by typing in the project box and can be ticked one after another. An item can belong to several projects, or to none.</li>
            <li>When a different company gives the warranty or support, it is entered as Warranty / support vendor. It is left blank when it is the same as the supplier.</li>
            <li>Invoices and other documents can be attached before saving. Select <b>Create item</b> to finish.</li>
          </ol>
          <div className="tip">For an OIC/User the button reads Submit for approval. The item is saved once an admin or inventory manager approves it.</div>
          <p>An existing item is changed with <b>Edit item</b> on its page. Every change is recorded in its history.</p>
        </div>}

        {add === 'Bulk import' && <div className="sub"><h3>Importing many items from Excel</h3><Flow />
          <p>This suits a delivery of many items, or an existing spreadsheet that is being moved into Trackline. It adds new items only and does not change items that already exist.</p>
          <h3>Steps</h3>
          <ol>
            <li>Open Inventory, then <b>Bulk import</b>, and download the Excel template.</li>
            <li>Read the <b>Instructions</b> sheet first. Then complete the Assets, Software Licenses and Spares sheets that are needed, one item per row from row 2. Orange headers with a red * are required and blue headers are optional.</li>
            <li>The header row is locked and must not be changed. The drop-downs are filled from Master data.</li>
            <li>On the Import page, choose the project for the file (an admin or inventory manager may leave it empty) and upload the file. Nothing is saved yet.</li>
            <li>Review every row. Problems are marked beside the field. A cell can be edited in the table, a row can be removed, or a value can be switched to one that exists.</li>
            <li>A value that is not yet in Master data, such as a new sub system, can be added on the spot by an admin or inventory manager.</li>
            <li>Select <b>Import</b>. By default every row must be clean. Alternatively only the valid rows are imported, and the skipped rows can be downloaded, corrected and uploaded again.</li>
          </ol>
          <div className="tip">An OIC/User can import into their own projects only, and the import waits for approval. Grant Numbers in that file are ignored.</div>
        </div>}
        </div>
      </>}

      {sec === 'Roles & access' && <div className="card docs"><h2>Who can do what</h2>
        <p>Every account has one of four roles. These limits are enforced by the server and not only hidden on screen.</p>
        <div className="sc"><table><thead><tr><th>Action</th>{ORDER.map((r) => <th key={r}>{ROLE_LABEL[r]}</th>)}</tr></thead>
          <tbody>{MATRIX.map(([a, ...c]) => <tr key={a}><td>{a}</td>{c.map((x, i) => <td key={i}>{x}</td>)}</tr>)}</tbody></table></div>
        <h3>OIC/User</h3><p>An OIC/User sees only the projects assigned to that account. When an item belongs to several projects, it is visible if at least one of them is assigned. Access to another project can be requested from the Inventory page.</p>
      </div>}

      {sec === 'Item fields' && <div className="card docs"><h2>What each field means</h2>
        <div className="sc"><table><thead><tr><th>Field</th><th>Assets</th><th>Licenses</th><th>Spares</th><th>Notes</th></tr></thead><tbody>
          {([
            ['Item name', '*', '*', '*', ''], ['Brand / Make', '*', '', '*', ''], ['OEM', '', '*', '', 'Original Equipment Manufacturer e.g. Microsoft'],
            ['Model / Version / edition', '*', 'opt', '', ''],
            ['Part number', '*', '', '*', 'NA if none'], ['Serial number', '*', '', '', 'NA if none. Real values are unique'], ['Grant Number', '', 'staff', '', 'Admin and inventory manager only'],
            ['Sub system', '*', '*', '*', 'Drop-down from Master data'], ['MSI Contract Reference', '*', '', '', 'Used once across all items'],
            ['Asset Owner/Custodian', 'opt', '', '', 'Person responsible for the asset'], ['Projects', 'opt', 'opt', 'opt', 'Several, or none'],
            ['Site', 'opt', '', 'opt', 'Drop-down from Master data'], ['Location (e.g. rack number)', '*', '', '*', 'Room / rack number'], ['Site/Location', '', 'opt', '', 'One optional field for software licenses'], ['MSI OIC', '*', '*', '*', 'The person responsible'],
            ['Client Reference Number', 'opt', 'opt', 'opt', 'Drop-down from Master data'], ['Vendor / supplier', 'opt', 'opt', 'opt', 'Who sold it'], ['Warranty / support vendor', 'opt', 'opt', '', 'Only when different from the supplier'],
            ['Quantity', '', '*', '', 'Software licenses'], ['Status', 'opt', 'Active / Inactive', '', 'Software license status'],
            ['Warranty / support start, end, terms', 'opt', 'opt', '', 'The end date drives the warranty alert'],
          ] as string[][]).map((r) => <tr key={r[0]}>{r.map((c, i) => <td key={i}>{c === '*' ? <b>Required</b> : c === 'opt' ? 'Optional' : c === 'staff' ? 'Staff only' : c || '—'}</td>)}</tr>)}
        </tbody></table></div></div>}

      {sec === 'Ongoing management' && <div className="tabs">{MANAGE.map((t) => <button key={t} className={t === mg ? 'on' : ''} onClick={() => setMg(t)}>{t}</button>)}</div>}

      {sec === 'Ongoing management' && mg === 'License expiry' && <div className="card docs"><h2>License expiry and renewal</h2>
        <ul>
          <li>Every license has an expiry date and an Active or Inactive status.</li>
          <li>About 30 days before that date, the license appears under <b>Alerts</b> as Renewal approaching, and it is counted on the Overview page.</li>
          <li>When the date passes, the license status becomes Inactive and an Expired alert is shown.</li>
          <li>On the license page, <b>Record renewal</b> sets the new expiry date, marks the license Active and can record the renewal cost in any currency.</li>
          <li>A license that is no longer needed can be marked <b>Inactive</b>.</li>
          <li>The Reports page lists licenses by expiry date and can be exported to Excel or PDF.</li>
        </ul>
        <div className="tip">Warranties work the same way for assets: an alert appears about 30 days before the Warranty / support end date.</div>
      </div>}

      {sec === 'Ongoing management' && mg === 'Contracts' && <div className="card docs"><h2>Vendor contracts</h2>
        <p>Contracts are kept on the vendor, under <b>Master data, Vendors</b>. They are visible to admins and inventory managers only.</p>
        <ol>
          <li>Open the vendor and select <b>+ Add contract</b>.</li>
          <li>Enter the contract reference (required), a title, the start and end dates and any remarks. A vendor can have several contracts, and each reference is used once per vendor.</li>
          <li>Add the documents for that contract: Contract, Amendment, SLA, Quotation or Other. PDFs and pictures open in the app, and Word and Excel files are downloaded.</li>
          <li>A contract that has ended is marked <b>Not active</b>, which keeps the record. Only an admin can remove a contract or a document completely.</li>
        </ol>
        <p>A vendor itself is marked <b>Active</b> or <b>Not active</b>. A not-active vendor cannot be chosen for new items but keeps its history. The vendor page also lists everything bought from it, including items for which it provides warranty or support.</p>
      </div>}

      {sec === 'Ongoing management' && mg === 'Equipment documents' && <div className="card docs"><h2>Equipment documents</h2>
        <p>Documents are attached to the item they belong to, either while adding the item or later from the item page.</p>
        <ul>
          <li><b>Document types:</b> Invoice, Warranty, Transmittal advice, Asset file or Other.</li>
          <li><b>File types:</b> PDF, JPG, PNG, Excel (xlsx) and Word (docx), up to 10 MB each.</li>
          <li><b>Viewing:</b> PDFs and pictures open inside the app. Word and Excel files cannot be shown by a browser, so they are downloaded.</li>
          <li><b>Sharing across items:</b> a document that covers several items, such as one invoice for ten laptops, is linked to all of them and stored once.</li>
          <li><b>Project and vendor pages</b> list every document of the items they contain.</li>
          <li><b>Access:</b> Viewers cannot see attachments. OIC/Users can see those in their projects. Only an admin can remove a document, and the removal is recorded in the audit trail.</li>
        </ul>
      </div>}

      {sec === 'Ongoing management' && mg === 'Stock take' && <div className="card docs"><h2>Stock take for spares and consumables</h2>
        <p>Trackline keeps a running balance for every spare. A stock take checks that balance against what is physically on the shelf.</p>
        <ol>
          <li>Open <b>Inventory, Spares &amp; stock</b>. The filters narrow the list to one site, project or sub system so that one store is counted at a time.</li>
          <li>Count the physical stock and compare it with the <b>On hand</b> column.</li>
          <li>Where the numbers differ, record the difference with <b>Stock in</b> (more found than recorded) or <b>Stock out</b> (less found), and enter "Stock take" as the reason.</li>
          <li>Each movement is saved in the item's <b>Log</b> with the quantity, the new balance, the reason, who recorded it and when. The log is the evidence of what was adjusted.</li>
          <li>Items at or below their threshold are marked <b>Low stock</b>, are counted on the Overview page and appear under Alerts, which shows what needs reordering.</li>
        </ol>
        <p>The threshold of a spare is changed with Edit item.</p>
      </div>}
    </>
  )
}
