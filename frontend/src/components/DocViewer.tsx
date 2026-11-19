/** Shows a PDF or picture inside the app. Other file types (Word, Excel) cannot be shown by the browser and are downloaded instead. */
export default function DocViewer({ name, type, url, downloadUrl, onClose }: { name: string; type: string; url: string; downloadUrl: string; onClose: () => void }) {
  return (
    <div className="modal" onClick={onClose}>
      <div className="dlg" style={{ width: 'min(960px, 96%)' }} onClick={(e) => e.stopPropagation()}>
        <div className="hd" style={{ marginBottom: 10 }}>
          <div><h2 style={{ wordBreak: 'break-word' }}>{name}</h2></div>
          <div className="row" style={{ margin: 0 }}>
            <a className="btn" href={downloadUrl}>Download</a>
            <button className="btn" onClick={onClose}>Close</button>
          </div>
        </div>
        {type === 'application/pdf'
          ? <iframe className="view" title={name} src={url} />
          : <img className="view img" alt={name} src={url} />}
      </div>
    </div>
  )
}
