export default function CostSummary({ router }) {
  const totalOps = router.operations.reduce((sum, op) => sum + op.op_cost, 0)
  const outsideOps = router.operations.filter(op => op.outside_processing).reduce((sum, op) => sum + op.op_cost, 0)
  const inHouseOps = totalOps - outsideOps

  return (
    <div className="bg-slate-900 border border-slate-800 rounded-2xl p-6">
      <h3 className="text-sm font-semibold text-slate-400 uppercase tracking-wider mb-4">Cost Breakdown</h3>
      <div className="space-y-3">
        <div className="flex justify-between items-center">
          <span className="text-sm text-slate-400">Material</span>
          <span className="text-sm font-mono text-white">${router.material_cost?.toFixed(2)}</span>
        </div>
        <div className="flex justify-between items-center">
          <span className="text-sm text-slate-400">In-House Operations</span>
          <span className="text-sm font-mono text-white">${inHouseOps.toFixed(2)}</span>
        </div>
        {outsideOps > 0 && (
          <div className="flex justify-between items-center">
            <span className="text-sm text-slate-400">Outside Processing</span>
            <span className="text-sm font-mono text-white">${outsideOps.toFixed(2)}</span>
          </div>
        )}
        <div className="flex justify-between items-center">
          <span className="text-sm text-slate-400">Packaging</span>
          <span className="text-sm font-mono text-white">$1.50</span>
        </div>
        <div className="border-t border-slate-800 pt-3">
          <div className="flex justify-between items-center">
            <span className="text-sm font-semibold text-white">Per Piece</span>
            <span className="text-lg font-bold font-mono text-cyan-400">${router.per_piece_cost?.toFixed(2)}</span>
          </div>
          <div className="flex justify-between items-center mt-1">
            <span className="text-sm font-semibold text-white">Batch ({router.batch_size} pcs)</span>
            <span className="text-lg font-bold font-mono text-white">${router.total_cost?.toFixed(2)}</span>
          </div>
        </div>
      </div>
    </div>
  )
}
