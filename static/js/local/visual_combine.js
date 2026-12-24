// Visual combine, in the browser: app/actions/visual_combine.py.
const LocalVisualCombine = {
  // The picks as [ file , qpdf page range ], pages that follow on together.
  runsOf( picks ) {
    const parts = [];
    for ( const pick of picks ) {
      const last = parts[ parts.length - 1 ];
      if ( last && last[ 0 ] === pick.file && pick.page === last[ 2 ] + 1 ) last[ 2 ] = pick.page;
      else parts.push( [ pick.file , pick.page , pick.page ] );
    }
    return parts.map( ( [ file , first , last ] ) => [ file , first === last ? String( first ) : first + "-" + last ] );
  },

  async run( qpdf , source , work , options , hooks , sourceName ) {
    hooks.progress( 0 , "" );
    const counts = hooks.sources.map( ( one ) => LocalSplit.pageCount( qpdf , one.path ) );
    let picks = options.pages || [];
    if ( !picks.length ) {
      picks = counts.flatMap( ( count , file ) => Array.from( { length: count } , ( _ , page ) => ( { file: file + 1 , page: page + 1 } ) ) );
    }
    if ( picks.some( ( pick ) => pick.file < 1 || pick.page < 1 || pick.file > counts.length || pick.page > counts[ pick.file - 1 ] ) ) throw new Error( "bad_pages" );
    const turned = {};
    picks.forEach( ( pick , index ) => {
      if ( pick.turn ) ( turned[ pick.turn ] = turned[ pick.turn ] || [] ).push( index );
    } );
    const turns = Object.fromEntries( Object.entries( turned ).map( ( [ angle , pages ] ) => [ angle , LocalPages.ranges( pages ) ] ) );
    const target = work + "/combined.pdf";
    await LocalCut.join( qpdf , this.runsOf( picks ).map( ( [ file , pages ] ) => [ hooks.sources[ file - 1 ].path , pages ] ) , target , { turns } );
    const name = LocalPages.stem( sourceName ) + " - combined.pdf";
    await hooks.output( name , target , { pages: picks.length , first_page: 1 , last_page: picks.length , title: "" } );
    hooks.progress( 1 , name );
    return { files: counts.length , pages: picks.length };
  },
};

if ( typeof module !== "undefined" && module.exports ) module.exports = { LocalVisualCombine };
